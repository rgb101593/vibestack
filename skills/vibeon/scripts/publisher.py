#!/usr/bin/env python3
"""Publish a validated documentation package to one configured Dropbox root.

Prepare is read-only. Apply requires the exact review token from prepare. Failed or
interrupted applications retain a local journal and remote lock for recovery.
"""
import argparse
import base64
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import urllib.error
import urllib.request
import uuid

MAX_FILE = 10 * 1024 * 1024
MAX_TOTAL = 50 * 1024 * 1024
MAX_MARKER = 1024 * 1024
ALLOWED = {'.md', '.json', '.svg', '.png', '.jpg', '.jpeg', '.webp', '.gif'}
MARKER = '_Publication.json'
LOCK = '_Publication.lock'


class PublicationError(Exception):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(data):
    return base64.b64encode(data).decode('ascii')


def decoded(data):
    return base64.b64decode(data.encode('ascii'), validate=True)


def stable(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('utf-8')


def safe_name(name):
    if not isinstance(name, str) or not name or len(name.encode('utf-8')) > 1024:
        raise PublicationError('invalid release path')
    parts = name.split('/')
    if (name.startswith('/') or '\\' in name or any(not p or p in ('.', '..') or p.startswith('.') for p in parts)
            or any(any(ord(c) < 32 or ord(c) == 127 for c in p) for p in parts)
            or PurePosixPath(name).suffix.lower() not in ALLOWED
            or parts[0].casefold() in {MARKER.casefold(), LOCK.casefold()}):
        raise PublicationError('unsafe or private release path')
    return name


def config_read(path):
    try:
        config = json.loads(Path(path).read_text(encoding='utf-8'))
        if not isinstance(config, dict) or set(config) != {'dropbox_root'}:
            raise ValueError()
        root = config['dropbox_root']
        if (not isinstance(root, str) or not root.startswith('/') or root.endswith('/') or len(root) > 900
                or '\\' in root or any(not p or p in ('.', '..') or p.startswith('.') for p in root[1:].split('/'))
                or any(ord(c) < 32 or ord(c) == 127 for c in root)):
            raise ValueError()
        return root
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        raise PublicationError('invalid publisher config')


def regular_file(path, limit):
    # Reject links in every component, including the package root.
    path = Path(os.path.abspath(path))
    for part in [path] + list(path.parents):
        if part.is_symlink():
            raise PublicationError('symlinks are not permitted in package paths')
    if not path.is_file() or path.stat().st_size > limit:
        raise PublicationError('package file missing or too large')
    data = path.read_bytes()
    if len(data) > limit:
        raise PublicationError('package file too large')
    return data


def load_package(package):
    try:
        manifest = json.loads(regular_file(Path(package) / 'manifest.json', MAX_MARKER))
        records = manifest['files']
        commit = manifest['source_commit']
        if not isinstance(records, dict) or not isinstance(commit, str) or not re.fullmatch(r'[0-9a-fA-F]{40,64}', commit):
            raise ValueError()
        files, seen, total = {}, set(), 0
        for name, record in records.items():
            safe_name(name)
            if name.casefold() in seen or not isinstance(record, dict):
                raise ValueError()
            seen.add(name.casefold())
            data = regular_file(Path(package) / 'content' / name, MAX_FILE)
            if (type(record.get('bytes')) is not int or record['bytes'] != len(data)
                    or record.get('sha256') != sha(data)):
                raise ValueError()
            total += len(data)
            if total > MAX_TOTAL:
                raise ValueError()
            files[name] = {'sha256': sha(data), 'bytes': len(data), 'data': encoded(data)}
        return {'source_commit': commit, 'files': files}
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
        raise PublicationError('invalid package or manifest')


class RejectRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class DropboxTransport:
    """Only fixed Dropbox API hosts are used; no tokens or response bodies in errors."""
    def __init__(self, token):
        if not token or '\n' in token or '\r' in token:
            raise PublicationError('Dropbox token is missing or invalid')
        self.token = token
        self.opener = urllib.request.build_opener(RejectRedirects())

    def _request(self, host, endpoint, payload, headers=None):
        req = urllib.request.Request('https://' + host + '.dropboxapi.com/2/files/' + endpoint,
            data=payload, headers={'Authorization': 'Bearer ' + self.token, **(headers or {})}, method='POST')
        try:
            with self.opener.open(req, timeout=45) as response:
                data = response.read(MAX_FILE + MAX_MARKER + 1)
                if len(data) > MAX_FILE + MAX_MARKER:
                    raise PublicationError('Dropbox response exceeds size limit')
                return data, response.headers
        except urllib.error.HTTPError as exc:
            # Only the structured not_found tag is treated as absence; all other
            # errors, including concurrent changes, are failures.
            try:
                body = json.loads(exc.read(65536))
                error = body.get('error', {})
                if exc.code == 409 and error.get('.tag') == 'path' and error.get('path', {}).get('.tag') == 'not_found':
                    return None, None
            except (ValueError, AttributeError):
                pass
            raise PublicationError('Dropbox request failed (HTTP {})'.format(exc.code)) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise PublicationError('Dropbox request failed or its result is uncertain') from None

    def metadata(self, path):
        data, _ = self._request('api', 'get_metadata', stable({'path': path}), {'Content-Type': 'application/json'})
        if data is None:
            return None
        try:
            obj = json.loads(data)
            if obj['.tag'] != 'file' or not isinstance(obj['rev'], str):
                raise ValueError()
            return {'rev': obj['rev'], 'bytes': obj['size']}
        except (ValueError, KeyError, TypeError):
            raise PublicationError('invalid Dropbox metadata') from None

    def read(self, path):
        data, headers = self._request('content', 'download', b'', {'Dropbox-API-Arg': json.dumps({'path': path}, ensure_ascii=True)})
        if data is None:
            return None
        try:
            meta = json.loads(headers['Dropbox-API-Result'])
            if not isinstance(meta['rev'], str) or meta['size'] != len(data):
                raise ValueError()
            return {'rev': meta['rev'], 'data': data}
        except (KeyError, ValueError, TypeError):
            raise PublicationError('invalid Dropbox download metadata') from None

    def write(self, path, data, rev):
        args = {'path': path, 'mode': {'.tag': 'update', 'update': rev} if rev else {'.tag': 'add'},
                'autorename': False, 'mute': True, 'strict_conflict': True}
        result, _ = self._request('content', 'upload', data,
            {'Content-Type': 'application/octet-stream', 'Dropbox-API-Arg': json.dumps(args, ensure_ascii=True)})
        if result is None:
            raise PublicationError('Dropbox write failed')
        try:
            response = json.loads(result)
            if not isinstance(response['rev'], str) or not response['rev']:
                raise ValueError()
            return response['rev']
        except (ValueError, KeyError, TypeError):
            raise PublicationError('Dropbox write acknowledgment uncertain') from None


    def delete(self, path, rev):
        if not isinstance(rev, str) or not rev:
            raise PublicationError('revision required for deletion')
        data, _ = self._request('api', 'delete_v2', stable({'path': path, 'parent_rev': rev}),
                                {'Content-Type': 'application/json'})
        if data is None:
            raise PublicationError('Dropbox deletion result is uncertain')


def remote_record(transport, path, limit=MAX_FILE):
    obj = transport.read(path)
    if obj is None:
        return None
    if not isinstance(obj.get('rev'), str) or not isinstance(obj.get('data'), bytes) or len(obj['data']) > limit:
        raise PublicationError('invalid or oversized reader file')
    return {'rev': obj['rev'], 'sha256': sha(obj['data']), 'bytes': len(obj['data']), 'data': encoded(obj['data'])}


def prior_records(marker):
    if marker is None:
        return {}
    try:
        value = json.loads(decoded(marker['data']))
        if value.get('complete') is not True or value.get('schema_version') != 1 or not isinstance(value['files'], dict):
            raise ValueError()
        seen = set()
        for name, record in value['files'].items():
            safe_name(name)
            if (name.casefold() in seen or not isinstance(record, dict)
                    or not re.fullmatch(r'[0-9a-f]{64}', record.get('sha256', ''))
                    or type(record.get('bytes')) is not int or not 0 <= record['bytes'] <= MAX_FILE):
                raise ValueError()
            seen.add(name.casefold())
        return value['files']
    except (KeyError, ValueError, TypeError, UnicodeError):
        raise PublicationError('existing publication marker is invalid') from None


def snapshot(transport, root, package):
    marker = remote_record(transport, root + '/' + MARKER, MAX_MARKER)
    previous = prior_records(marker)
    names = set(previous) | set(package['files'])
    if len({name.casefold() for name in names}) != len(names):
        raise PublicationError('case-colliding reader paths')
    old, total = {}, 0
    for name in sorted(names):
        safe_name(name)
        record = remote_record(transport, root + '/' + name)
        if name in previous:
            if record is None or record['sha256'] != previous[name]['sha256'] or record['bytes'] != previous[name]['bytes']:
                raise PublicationError('reader file differs from last verified publication: ' + name)
        elif record is not None:
            raise PublicationError('untracked reader file already exists: ' + name)
        if record is not None:
            total += record['bytes']
            if total > MAX_TOTAL:
                raise PublicationError('reader snapshot exceeds size limit')
        old[name] = record
    return {'marker': marker, 'files': old}


def prepare(transport, root, package_path):
    package = load_package(package_path)
    before = snapshot(transport, root, package)
    approval = sha(stable({'root': root, 'package': package, 'before': before}))
    changed = [n for n, r in package['files'].items() if before['files'][n] is None or before['files'][n]['sha256'] != r['sha256']]
    return {'review_token': approval, 'source_commit': package['source_commit'], 'root': root,
            'upload': sorted(changed), 'unchanged': sorted(set(package['files']) - set(changed)),
            'preserve_older_files': sorted(set(before['files']) - set(package['files']))}


def journal_dir(path):
    """Open each directory without following symlinks; the parent must exist."""
    path = Path(os.path.abspath(path))
    if path.name in ('', '.', '..'):
        raise PublicationError('invalid journal path')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for component in path.parent.parts[1:]:
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd, path.name
    except OSError:
        os.close(fd)
        raise PublicationError('journal parent is missing or contains a symlink') from None


def journal_check(fd, name, required=False):
    try:
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        if required:
            raise PublicationError('journal does not exist') from None
        return False
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) & 0o077):
        raise PublicationError('journal path is not a private regular file')
    return True


def save_journal(path, journal):
    fd, name = journal_dir(path)
    temp = '.publisher-' + uuid.uuid4().hex
    try:
        journal_check(fd, name)
        out_fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            with os.fdopen(out_fd, 'wb') as out:
                out.write(stable(journal)); out.flush(); os.fsync(out.fileno())
            os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
            os.fsync(fd)
        finally:
            try:
                os.unlink(temp, dir_fd=fd)
            except FileNotFoundError:
                pass
    finally:
        os.close(fd)


def read_journal(path):
    fd, name = journal_dir(path)
    try:
        journal_check(fd, name, required=True)
        file_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
        with os.fdopen(file_fd, 'rb') as file:
            info = os.fstat(file.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) & 0o077 or info.st_size > MAX_TOTAL * 4):
                raise PublicationError('invalid journal file')
            data = file.read(MAX_TOTAL * 4 + 1)
            if len(data) > MAX_TOTAL * 4:
                raise PublicationError('invalid journal file')
            return json.loads(data)
    finally:
        os.close(fd)


@contextlib.contextmanager
def local_lock(path):
    fd, name = journal_dir(path)
    try:
        try:
            lock_fd = os.open(name + '.local-lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        except OSError:
            raise PublicationError('invalid local journal lock') from None
        with os.fdopen(lock_fd, 'a+b') as file:
            info = os.fstat(file.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) & 0o077):
                raise PublicationError('invalid local journal lock')
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise PublicationError('journal is in use') from None
            yield
    finally:
        os.close(fd)


def acquire(transport, journal):
    path = journal['root'] + '/' + LOCK
    owner = stable({'owner': journal['id']})
    existing = remote_record(transport, path, MAX_MARKER)
    if existing and decoded(existing['data']) == owner:
        return
    if existing and decoded(existing['data']) != stable({'owner': None}):
        raise PublicationError('destination is locked by another publication')
    transport.write(path, owner, existing['rev'] if existing else None)


def release(transport, journal):
    path = journal['root'] + '/' + LOCK
    existing = remote_record(transport, path, MAX_MARKER)
    if existing and decoded(existing['data']) == stable({'owner': None}):
        return
    if not existing or decoded(existing['data']) != stable({'owner': journal['id']}):
        raise PublicationError('destination lock changed')
    transport.write(path, stable({'owner': None}), existing['rev'])


def ensure_file(transport, path, desired, before, journal, journal_path, key):
    current = remote_record(transport, path, MAX_FILE if key != MARKER else MAX_MARKER)
    if current and current['sha256'] == sha(desired) and current['bytes'] == len(desired):
        return current
    if ((current is None) != (before is None) or
            (current is not None and (current['rev'] != before['rev'] or current['sha256'] != before['sha256']))):
        raise PublicationError('reader file changed during publication: ' + path.rsplit('/', 1)[-1])
    # Persist intent before the RPC and its returned revision before readback.
    # A missing receipt after a crash is deliberately not proof of ownership.
    journal['writes'][key] = {'state': 'pending'}
    save_journal(journal_path, journal)
    rev = transport.write(path, desired, before['rev'] if before else None)
    if not isinstance(rev, str) or not rev:
        raise PublicationError('upload acknowledgment is invalid')
    journal['writes'][key] = {'state': 'owned', 'rev': rev}
    save_journal(journal_path, journal)
    current = remote_record(transport, path, MAX_FILE if key != MARKER else MAX_MARKER)
    if not current or current['rev'] != rev or current['sha256'] != sha(desired) or current['bytes'] != len(desired):
        raise PublicationError('reader readback failed')
    return current


def run_journal(transport, path, journal):
    acquire(transport, journal)
    root, package, before = journal['root'], journal['package'], journal['before']
    receipts = {}
    for name in sorted(package['files']):
        desired = decoded(package['files'][name]['data'])
        record = ensure_file(transport, root + '/' + name, desired, before['files'][name], journal, path, name)
        receipts[name] = {'sha256': record['sha256'], 'bytes': record['bytes']}
    # Check every file again immediately before the marker, including preserved files.
    for name, old in before['files'].items():
        current = remote_record(transport, root + '/' + name)
        expected = package['files'].get(name) or old
        if not current or current['sha256'] != expected['sha256'] or current['bytes'] != expected['bytes']:
            raise PublicationError('reader changed before publication verification: ' + name)
    marker = {'schema_version': 1, 'complete': True, 'source_commit': package['source_commit'],
              'verified_at': journal['verified_at'],
              'files': {n: {'sha256': r['sha256'], 'bytes': r['bytes']} for n, r in package['files'].items()},
              'failed_or_missing': [], 'readbacks': receipts,
              'preserved_older_files': sorted(set(before['files']) - set(package['files']))}
    marker_bytes = stable(marker) + b'\n'
    if len(marker_bytes) > MAX_MARKER:
        raise PublicationError('completion marker exceeds size limit')
    ensure_file(transport, root + '/' + MARKER, marker_bytes, before['marker'], journal, path, MARKER)
    journal['complete'] = True
    save_journal(path, journal)
    release(transport, journal)
    return {'complete': True, 'source_commit': package['source_commit'], 'journal': str(path)}


def apply(transport, root, package_path, journal_path, accepted_token):
    with local_lock(journal_path):
        fd, name = journal_dir(journal_path)
        try:
            if journal_check(fd, name):
                raise PublicationError('journal already exists; use recover or choose a new journal')
        finally:
            os.close(fd)
        package = load_package(package_path)
        before = snapshot(transport, root, package)
        actual = sha(stable({'root': root, 'package': package, 'before': before}))
        if not accepted_token or accepted_token != actual:
            raise PublicationError('review token does not match current package and reader state')
        if before['marker'] is not None:
            previous_marker = json.loads(decoded(before['marker']['data']))
            current_files = {n: {'sha256': r['sha256'], 'bytes': r['bytes']} for n, r in package['files'].items()}
            if previous_marker.get('source_commit') == package['source_commit'] and previous_marker['files'] == current_files:
                return {'complete': True, 'already_current': True, 'source_commit': package['source_commit']}
        journal = {'version': 1, 'id': uuid.uuid4().hex, 'root': root, 'package': package, 'before': before,
                   'verified_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'complete': False,
                   'writes': {}, 'rollback_started': False, 'rolled_back': False}
        save_journal(journal_path, journal)
        return run_journal(transport, journal_path, journal)


def validate_journal(journal):
    try:
        if not isinstance(journal.get('writes'), dict) or not isinstance(journal.get('rollback_started'), bool):
            raise ValueError()
        for name, entry in journal['writes'].items():
            if name != MARKER:
                safe_name(name)
            if not isinstance(entry, dict) or entry.get('state') not in ('pending', 'owned'):
                raise ValueError()
            if entry['state'] == 'owned' and (not isinstance(entry.get('rev'), str) or not entry['rev']):
                raise ValueError()
        if not re.fullmatch(r'[0-9a-f]{32}', journal['id']) or not isinstance(journal['package']['files'], dict):
            raise ValueError()
        package = journal['package']
        if not re.fullmatch(r'[0-9a-fA-F]{40,64}', package['source_commit']):
            raise ValueError()
        if not set(package['files']) <= set(journal['before']['files']):
            raise ValueError()
        total = 0
        for name, record in package['files'].items():
            safe_name(name)
            data = decoded(record['data'])
            total += len(data)
            if len(data) > MAX_FILE or total > MAX_TOTAL or record['bytes'] != len(data) or record['sha256'] != sha(data):
                raise ValueError()
        for name, record in journal['before']['files'].items():
            safe_name(name)
            if record is not None:
                data = decoded(record['data'])
                if len(data) > MAX_FILE or record['bytes'] != len(data) or record['sha256'] != sha(data) or not isinstance(record['rev'], str):
                    raise ValueError()
        marker = journal['before']['marker']
        if marker is not None:
            data = decoded(marker['data'])
            if len(data) > MAX_MARKER or marker['bytes'] != len(data) or marker['sha256'] != sha(data) or not isinstance(marker['rev'], str):
                raise ValueError()
            prior_records(marker)
    except (KeyError, TypeError, ValueError):
        raise PublicationError('invalid recovery journal') from None


def recover(transport, root, journal_path):
    with local_lock(journal_path):
        try:
            journal = read_journal(journal_path)
            if journal['version'] != 1 or journal['root'] != root:
                raise ValueError()
        except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError):
            raise PublicationError('invalid journal or destination mismatch') from None
        validate_journal(journal)
        if journal.get('rollback_started'):
            raise PublicationError('rollback was started; resume rollback instead')
        if journal.get('complete') is True:
            lock = remote_record(transport, root + '/' + LOCK, MAX_MARKER)
            if lock and decoded(lock['data']) == stable({'owner': journal['id']}):
                release(transport, journal)
            return {'historically_completed': True, 'current_state_verified': False, 'source_commit': journal['package']['source_commit']}
        return run_journal(transport, journal_path, journal)


def restore_one(transport, journal, key, before, preflight=False):
    path = journal['root'] + '/' + key
    current = remote_record(transport, path, MAX_MARKER if key == MARKER else MAX_FILE)
    if before is None and current is None:
        return
    if before is not None and current is not None and current['sha256'] == before['sha256'] and current['bytes'] == before['bytes']:
        return
    owned = journal['writes'].get(key)
    if (current is None or not owned or owned.get('state') != 'owned'
            or current['rev'] != owned.get('rev')):
        raise PublicationError('rollback cannot prove ownership or reader changed: ' + key)
    if preflight:
        return
    if before is None:
        transport.delete(path, current['rev'])
        if remote_record(transport, path, MAX_MARKER if key == MARKER else MAX_FILE) is not None:
            raise PublicationError('rollback delete readback failed: ' + key)
    else:
        transport.write(path, decoded(before['data']), current['rev'])
        restored = remote_record(transport, path, MAX_MARKER if key == MARKER else MAX_FILE)
        if not restored or restored['sha256'] != before['sha256'] or restored['bytes'] != before['bytes']:
            raise PublicationError('rollback readback failed: ' + key)


def rollback(transport, root, journal_path):
    with local_lock(journal_path):
        try:
            journal = read_journal(journal_path)
            if journal['version'] != 1 or journal['root'] != root:
                raise ValueError()
        except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError):
            raise PublicationError('invalid journal or destination mismatch') from None
        validate_journal(journal)
        if journal.get('rolled_back') is True:
            lock = remote_record(transport, root + '/' + LOCK, MAX_MARKER)
            if lock and decoded(lock['data']) == stable({'owner': journal['id']}):
                release(transport, journal)
            return {'historically_rolled_back': True, 'current_state_verified': False}
        journal['rollback_started'] = True
        save_journal(journal_path, journal)
        acquire(transport, journal)
        before = journal['before']
        for name, old in sorted(before['files'].items()):
            restore_one(transport, journal, name, old, preflight=True)
        restore_one(transport, journal, MARKER, before['marker'], preflight=True)
        for name, old in sorted(before['files'].items()):
            restore_one(transport, journal, name, old)
        # Verify all prior bytes, including unchanged or retained files, before
        # restoring the previous completion marker.
        for name, old in before['files'].items():
            current = remote_record(transport, root + '/' + name)
            if old is None:
                if current is not None:
                    raise PublicationError('new file remains after rollback: ' + name)
            elif current is None or current['sha256'] != old['sha256'] or current['bytes'] != old['bytes']:
                raise PublicationError('prior reader readback failed: ' + name)
        restore_one(transport, journal, MARKER, before['marker'])
        current = remote_record(transport, root + '/' + MARKER, MAX_MARKER)
        old = before['marker']
        if ((old is None and current is not None) or
                (old is not None and (current is None or current['sha256'] != old['sha256'] or current['bytes'] != old['bytes']))):
            raise PublicationError('prior marker readback failed')
        journal['rolled_back'] = True
        save_journal(journal_path, journal)
        release(transport, journal)
        return {'rolled_back': True, 'source_commit': journal['package']['source_commit']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'apply', 'recover', 'rollback'])
    parser.add_argument('--config', required=True)
    parser.add_argument('--package')
    parser.add_argument('--journal')
    parser.add_argument('--accept-review')
    args = parser.parse_args()
    try:
        root = config_read(args.config)
        transport = DropboxTransport(os.environ.get('VIBESTACK_DROPBOX_TOKEN'))
        if args.command in ('prepare', 'apply') and not args.package:
            raise PublicationError('package is required')
        if args.command in ('apply', 'recover', 'rollback') and not args.journal:
            raise PublicationError('journal is required')
        if args.command == 'prepare':
            result = prepare(transport, root, args.package)
        elif args.command == 'apply':
            result = apply(transport, root, args.package, args.journal, args.accept_review)
        elif args.command == 'recover':
            result = recover(transport, root, args.journal)
        else:
            result = rollback(transport, root, args.journal)
        print(json.dumps(result, indent=2))
    except PublicationError as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()

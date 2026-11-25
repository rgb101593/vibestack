#!/usr/bin/env python3
"""Queue explicitly reviewed documentation releases for a deterministic worker."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import uuid

import publisher
import publisher_keychain


class QueueError(Exception):
    pass


def config(path):
    try:
        path = Path(path)
        info = path.stat()
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError()
        c = json.loads(publisher.regular_file(path, 16384))
        required = {'spool', 'publisher_config', 'credentials', 'source_repository'}
        if not isinstance(c, dict) or not required <= set(c) or set(c) - required - {'accepted_ref'}:
            raise ValueError()
        for key in required:
            if not isinstance(c[key], str) or not os.path.isabs(c[key]):
                raise ValueError()
        ref = c.get('accepted_ref', 'refs/remotes/origin/main')
        if not isinstance(ref, str) or not re.fullmatch(r'refs/[A-Za-z0-9._/-]+', ref) or '..' in ref or '//' in ref or ref.endswith(('/', '.')):
            raise ValueError()
        c['accepted_ref'] = ref
        return c
    except (OSError, TypeError, ValueError, publisher.PublicationError):
        raise QueueError('invalid private runtime configuration') from None


def spool_dir(c):
    path = Path(c['spool'])
    try:
        path.mkdir(mode=0o700, exist_ok=True)
        fd, _ = publisher.journal_dir(path / 'probe')
        try:
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
                raise ValueError()
        finally:
            os.close(fd)
        return path
    except (OSError, ValueError, publisher.PublicationError):
        raise QueueError('spool must be an existing private local directory') from None


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null',
               GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    result = subprocess.run(['git', '-C', repo, *args], capture_output=True, timeout=30, env=env)
    if result.returncode:
        raise QueueError('source revision is not accepted or source cannot be read')
    return result.stdout


def verify_source(c, package):
    commit = package['source_commit']
    git(c['source_repository'], 'cat-file', '-e', commit + '^{commit}')
    try:
        accepted_head = git(c['source_repository'], 'rev-parse', '--verify', c['accepted_ref'] + '^{commit}').decode('ascii').strip()
        if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', accepted_head):
            raise ValueError()
    except (UnicodeError, ValueError):
        raise QueueError('accepted source reference is invalid') from None
    git(c['source_repository'], 'merge-base', '--is-ancestor', commit, accepted_head)
    tree = git(c['source_repository'], 'ls-tree', '-r', '-z', '--full-tree', commit, '--', 'vault')
    entries = {}
    try:
        for item in tree.split(b'\0'):
            if not item:
                continue
            attrs, raw_name = item.split(b'\t', 1)
            mode, kind, blob_id = attrs.decode('ascii').split(' ')
            filename = raw_name.decode('utf-8')
            if mode not in ('100644', '100755') or kind != 'blob' or not filename.startswith('vault/'):
                raise ValueError()
            name = publisher.safe_name(filename[6:])
            if name in entries:
                raise ValueError()
            entries[name] = blob_id
        if set(entries) != set(package['files']):
            raise ValueError()
        for name, record in package['files'].items():
            size = int(git(c['source_repository'], 'cat-file', '-s', entries[name]).strip())
            if size != record['bytes'] or size > publisher.MAX_FILE:
                raise ValueError()
            blob = git(c['source_repository'], 'show', '--no-textconv', commit + ':vault/' + name)
            if len(blob) != record['bytes'] or publisher.sha(blob) != record['sha256']:
                raise ValueError()
    except (ValueError, UnicodeError, publisher.PublicationError):
        raise QueueError('package does not exactly match the accepted source tree') from None
    return accepted_head


def write_bytes(path, data, mode=0o600):
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, 'wb') as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def enqueue(c, package_path, token, evidence):
    if not isinstance(token, str) or not re.fullmatch(r'[0-9a-f]{64}', token):
        raise QueueError('invalid review token')
    if not isinstance(evidence, str) or not evidence.strip() or len(evidence.encode('utf-8')) > 2000 or any(ord(ch) < 32 for ch in evidence):
        raise QueueError('review evidence is required')
    package = publisher.load_package(package_path)
    accepted_head = verify_source(c, package)
    root = publisher.config_read(c['publisher_config'])
    spool = spool_dir(c)
    job_id = uuid.uuid4().hex
    stage = spool / ('.staging-' + job_id)
    stage.mkdir(mode=0o700)
    try:
        dest = stage / 'package'
        content = dest / 'content'
        content.mkdir(mode=0o700, parents=True)
        for name, record in package['files'].items():
            path = content / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            write_bytes(path, publisher.decoded(record['data']), 0o400)
        manifest = {'source_commit': package['source_commit'],
                    'files': {n: {'sha256': r['sha256'], 'bytes': r['bytes']} for n, r in package['files'].items()}}
        write_bytes(dest / 'manifest.json', publisher.stable(manifest), 0o400)
        for current, _, _ in os.walk(dest, topdown=False):
            os.chmod(current, 0o500)
            directory = os.open(current, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        job = {'id': job_id, 'status': 'pending', 'source_commit': package['source_commit'],
               'package_digest': publisher.sha(publisher.stable(package)), 'review_token': token,
               'review_evidence': evidence, 'root': root,
               'accepted_ref': c['accepted_ref'], 'accepted_head': accepted_head,
               'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
        publisher.save_journal(stage / 'job.json', job)
        # Job creation is visible only after the complete snapshot and metadata exist.
        os.rename(stage, spool / job_id)
        fd = os.open(str(spool), os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {'job_id': job_id, 'status': 'pending', 'source_commit': package['source_commit']}


def read_job(path):
    try:
        job = publisher.read_journal(path / 'job.json')
        if (not isinstance(job, dict) or job['id'] != path.name or
                job['status'] not in ('pending', 'running', 'published', 'blocked')):
            raise ValueError()
        return job
    except (OSError, KeyError, ValueError, TypeError, publisher.PublicationError):
        raise QueueError('invalid queue job') from None


def job_path(spool, job_id):
    if not isinstance(job_id, str) or not re.fullmatch(r'[0-9a-f]{32}', job_id):
        raise QueueError('invalid job identifier')
    path = spool / job_id
    if path.is_symlink() or not path.is_dir():
        raise QueueError('job not found')
    return path


def retry(c, job_id):
    spool = spool_dir(c)
    with publisher.local_lock(spool / 'worker'):
        path = job_path(spool, job_id)
        job = read_job(path)
        if job['status'] != 'blocked':
            raise QueueError('only blocked jobs can be retried')
        journal = path / 'journal.json'
        if os.path.lexists(journal):
            try:
                if publisher.read_journal(journal).get('rollback_started'):
                    raise QueueError('rollback started; resolve it before retrying')
            except (OSError, ValueError, TypeError, publisher.PublicationError):
                raise QueueError('journal cannot be inspected safely') from None
        job['status'] = 'pending'
        job.pop('error', None)
        publisher.save_journal(path / 'job.json', job)
    return {'job_id': job_id, 'status': 'pending'}


def run(c, token_provider=None, transport_factory=None):
    spool = spool_dir(c)
    token_provider = token_provider or publisher_keychain.access_token
    transport_factory = transport_factory or publisher.DropboxTransport
    with publisher.local_lock(spool / 'worker'):
        candidates = []
        blocked = []
        for path in spool.iterdir():
            if re.fullmatch(r'[0-9a-f]{32}', path.name):
                path = job_path(spool, path.name)
                job = read_job(path)
                if job['status'] == 'blocked':
                    blocked.append((job['created_at'], path.name))
                if job['status'] in ('running', 'pending'):
                    candidates.append((0 if job['status'] == 'running' else 1, job['created_at'], path, job))
        if blocked and not any(item[0] == 0 for item in candidates):
            return {'status': 'blocked', 'job_id': min(blocked)[1], 'processed': 0,
                    'error': 'A blocked job must be resolved before the queue can continue.'}
        if not candidates:
            return {'status': 'idle', 'processed': 0}
        processed = 0
        for priority, _, path, job in sorted(candidates):
            if blocked and priority != 0:
                return {'status': 'blocked', 'job_id': min(blocked)[1], 'processed': processed,
                        'error': 'A blocked job must be resolved before the queue can continue.'}
            job['status'] = 'running'
            publisher.save_journal(path / 'job.json', job)
            stage = 'destination validation'
            try:
                root = publisher.config_read(c['publisher_config'])
                if root != job['root']:
                    raise QueueError('destination changed')
                journal = path / 'journal.json'
                recovering = os.path.lexists(journal)
                if recovering:
                    stage = 'journal validation'
                    saved = publisher.read_journal(journal)
                    package = saved['package']
                    if (saved['root'] != root or package['source_commit'] != job['source_commit']
                            or publisher.sha(publisher.stable(package)) != job['package_digest']):
                        raise QueueError('journal does not match queued release')
                else:
                    stage = 'package validation'
                    package = publisher.load_package(path / 'package')
                    if package['source_commit'] != job['source_commit'] or publisher.sha(publisher.stable(package)) != job['package_digest']:
                        raise QueueError('queued snapshot changed')
                stage = 'credential refresh'
                transport = transport_factory(token_provider(c['credentials']))
                stage = 'publication or recovery'
                if recovering:
                    result = publisher.recover(transport, root, journal)
                else:
                    result = publisher.apply(transport, root, path / 'package', journal, job['review_token'])
                if result.get('complete') is not True and result.get('historically_completed') is not True:
                    raise QueueError('publisher returned no completion receipt')
                job['status'] = 'published'
                job['receipt'] = {k: result[k] for k in ('complete', 'already_current', 'historically_completed', 'source_commit') if k in result}
                job['receipt']['current_state_verified'] = not bool(result.get('historically_completed'))
                publisher.save_journal(path / 'job.json', job)
                processed += 1
            except Exception as exc:
                job['status'] = 'blocked'
                if isinstance(exc, (QueueError, publisher.PublicationError)):
                    detail = ''.join(ch if ord(ch) >= 32 and ord(ch) != 127 else ' ' for ch in str(exc))[:300]
                    job['error'] = 'Stopped during ' + stage + ': ' + detail
                else:
                    job['error'] = 'Stopped during ' + stage + '; inspect local job state before retrying.'
                publisher.save_journal(path / 'job.json', job)
                return {'status': 'blocked', 'job_id': path.name, 'processed': processed, 'error': job['error']}
        return {'status': 'published', 'processed': processed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['enqueue', 'run', 'retry'])
    parser.add_argument('--runtime', required=True)
    parser.add_argument('--package')
    parser.add_argument('--review-token')
    parser.add_argument('--review-evidence')
    parser.add_argument('--job')
    args = parser.parse_args()
    try:
        c = config(args.runtime)
        if args.command == 'enqueue':
            if not args.package:
                raise QueueError('package is required')
            result = enqueue(c, args.package, args.review_token, args.review_evidence)
        elif args.command == 'retry':
            result = retry(c, args.job)
        else:
            result = run(c)
        print(json.dumps(result))
        if result['status'] == 'blocked':
            raise SystemExit(1)
    except (QueueError, publisher.PublicationError, OSError, subprocess.SubprocessError):
        parser.exit(1, 'Queue operation failed; check local configuration or job state.\n')


if __name__ == '__main__':
    main()

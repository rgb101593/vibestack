"""One immutable JSON record per commitment, selected by one atomic index.

Only the holder of vibestack.locked(common) may commit. A legacy file or the
last published index stays authoritative until every new record is durable.
"""
import json
import os
from time import time as now

import routing
import vibestack as v
from scratch_store import RETENTION_SECONDS, UnsafeStoreError


def validate_task(key, row):
    v.checked_id(key, 'task ID')
    if (not isinstance(row, dict) or row.get('state') not in ('open','blocked','done','cancelled')
            or not isinstance(row.get('objective'), str) or not isinstance(row.get('documents'), dict)
            or not isinstance(row.get('history'), list) or 'packet' not in row or 'routing' not in row
            or any(not isinstance(doc, dict) or 'state' not in doc for doc in row['documents'].values())
            or (row['packet'] is not None and (not isinstance(row['packet'], dict) or 'state' not in row['packet']))):
        raise v.Conflict('Invalid task record: ' + key)


def outstanding(row):
    return (row['state'] in ('open','blocked') or bool(routing.pending(row))
            or bool(row.get('packet') and row['packet']['state'] != 'reviewed')
            or any(d['state'] not in ('published','not_needed') for d in row['documents'].values())
            or row.get('issue', {}).get('state') == 'open')


def settled(path, key, row):
    if outstanding(row) or not row.get('evidence') or row.get('blocker_check'):
        return False
    if row['state'] == 'done' and (not row.get('routing') or not row['documents']):
        return False
    if any(job['state'] not in ('reviewed','stopped') for job in row.get('workers', {}).values()):
        return False
    cancelled = row.get('cancelled_packet')
    if cancelled and (not cancelled.get('evidence') or cancelled.get('disposition') not in ('never_sent','stopped')):
        return False
    import scratch
    try:
        retention = scratch.retention(path.parents[2], path.stem, key)
    except (OSError, ValueError, UnsafeStoreError, v.Conflict):
        return False
    # A scheduled deadline remains owned by the independent scratch store.
    return retention in ('absent','kept','scheduled')


def directory(path):
    folder = path.with_suffix('.records')
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise v.Conflict('Unsafe task records directory')
    return folder


def index(path):
    value = v.load_json(path, {'version': 0, 'tasks': {}})
    if not isinstance(value, dict) or type(value.get('version')) is not int or value['version'] < 0:
        raise v.Conflict('Invalid commitment ledger')
    if set(value) == {'tasks','version'} and isinstance(value['tasks'], dict):
        for key, row in value['tasks'].items():
            validate_task(key, row)
        return value
    if (set(value) != {'format','version','active','archive'} or value['format'] != 2
            or not isinstance(value['active'], dict) or not isinstance(value['archive'], dict)
            or value['active'].keys() & value['archive'].keys()):
        raise v.Conflict('Invalid commitment index')
    for key, digest in value['active'].items():
        v.checked_id(key, 'task ID')
        check_hash(digest)
    for key, ref in value['archive'].items():
        v.checked_id(key, 'task ID')
        if (not isinstance(ref, list) or len(ref) != 2 or
                (ref[1] is not None and type(ref[1]) is not int)):
            raise v.Conflict('Invalid archived task reference')
        check_hash(ref[0])
    return value


def check_hash(digest):
    if not isinstance(digest, str) or not v.HEX.fullmatch(digest):
        raise v.Conflict('Invalid task digest')
    return digest


def fetch(folder, key, digest):
    data = v.read_regular(folder / (digest + '.json'))
    if data is None or v.file_hash(data) != digest:
        raise v.Conflict('Missing or changed task record: ' + key)
    record = json.loads(data)
    if record.get('id') != key:
        raise v.Conflict('Task record identity mismatch')
    validate_task(key, record.get('task'))
    return record['task']


def load(path, *, active=False, include=None):
    """Read one generation. Retry a racing reader if old records were retired."""
    for attempt in range(3):
        snapshot = index(path)
        if 'tasks' in snapshot:
            return snapshot
        folder = directory(path)
        refs = dict(snapshot['active'])
        refs.update((key, ref[0]) for key, ref in snapshot['archive'].items()
                    if not active or key == include)
        try:
            rows = {key: fetch(folder, key, digest) for key, digest in refs.items()}
        except (OSError, v.Conflict):
            if attempt < 2 and index(path) != snapshot:
                continue
            raise
        return {'version': snapshot['version'], 'tasks': rows}


def sync(folder):
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def recover(folder, snapshot):
    """Only retire records named by our write intent and absent from the live index."""
    pending = folder / '.pending'
    intent = v.load_json(pending)
    if intent is None:
        return
    if not isinstance(intent, list):
        raise v.Conflict('Invalid task write intent')
    keep = set(snapshot.get('active', {}).values())
    keep.update(ref[0] for ref in snapshot.get('archive', {}).values())
    for digest in intent:
        if check_hash(digest) not in keep:
            target = folder / (digest + '.json')
            data = v.read_regular(target)
            if data is not None:
                if v.file_hash(data) != digest:
                    raise v.Conflict('Changed obsolete record retained for review')
                target.unlink()
    pending.unlink()


def commit(path, ledger, changed):
    before = index(path)
    if before['version'] + 1 != ledger['version']:
        raise v.Conflict('Commitments changed during write')
    folder = directory(path)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    recover(folder, before)
    stamp = int(now())
    active = dict(before.get('active', {}))
    archive = dict(before.get('archive', {}))
    writes, retired, compacted = {}, [], set()
    rows = ledger['tasks']
    # Legacy migration and outstanding closeouts are revisited without loading cold history.
    keys = set(rows) if 'tasks' in before else {changed}
    keys.update(key for key in active if rows[key]['state'] in ('done','cancelled'))
    for key, (digest, since) in list(archive.items()):
        if key != changed and since is not None and stamp - since >= RETENTION_SECONDS:
            row = fetch(folder, key, digest)
            if not settled(path, key, row):
                continue
            # Keep acceptance, assignment, final evidence and the last event for scratch age.
            # Identity reuse checks must survive pruning, even across reroutes.
            row['history'] = [{k: e[k] for k in ('action', 'at', 'job', 'agent_id') if k in e}
                              for e in row['history'][:-1] if 'job' in e or 'agent_id' in e] + row['history'][-1:]
            rows[key] = row
            keys.add(key)
            compacted.add(key)
    for key in keys:
        row = rows[key]
        validate_task(key, row)
        data = v.encoded({'id': key, 'task': row})
        digest = v.file_hash(data)
        old = active.pop(key, None)
        if key in archive:
            old = archive.pop(key)[0]
        if old != digest:
            writes[digest] = data
            if old:
                retired.append(old)
        if settled(path, key, row):
            archive[key] = [digest, None if key in compacted or len(row['history']) <= 1 else stamp]
        else:
            active[key] = digest
    after = dict(format=2, version=ledger['version'], active=active, archive=archive)
    v.atomic_write(folder / '.pending', v.encoded(retired + list(writes)))
    for digest, data in writes.items():
        target = folder / (digest + '.json')
        if v.read_regular(target) is not None:
            raise v.Conflict('Unexpected pre-existing task record')
        v.atomic_write(target, data)
    sync(folder)
    v.atomic_write(path, (json.dumps(after, sort_keys=True, separators=(',', ':')) + '\n').encode())
    try:
        sync(path.parent)
        recover(folder, after)
    except (OSError, v.Conflict):
        # Publication has succeeded. A later writer retries retirement under the same lock.
        ledger['maintenance'] = 'Check pending record retirement before the next write.'

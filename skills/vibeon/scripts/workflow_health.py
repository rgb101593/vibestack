"""Local, bounded preflight. Never activates, publishes, or starts a worker."""
from contextlib import contextmanager
import os
from pathlib import Path
import tempfile

import task_store
import verification
import vibestack as v
from scratch_store import UnsafeStoreError

ERRORS = (v.Conflict, OSError, ValueError, TypeError, KeyError, UnsafeStoreError)


def probe_directory(folder, probe):
    if not os.access(folder, os.W_OK | os.X_OK):
        raise v.Conflict('Task directory is not writable')
    if probe:
        with tempfile.TemporaryFile(dir=folder) as handle:
            handle.write(b'vibeon')
            handle.flush()
            os.fsync(handle.fileno())


def release(info, expected=None):
    if not info['installed'] or info['role'] != 'main':
        raise v.Conflict('Repair the installation or select the registered Main')
    if expected and info['release'] != expected:
        raise v.Conflict('Installed release differs from the requested release')
    package = Path(__file__).resolve().parents[1]
    if v.package_digest(v.package_files(package)) != info['release']:
        raise v.Conflict('Reload the installed helper before continuing')
    # A linked checkout may still point at the previous release.
    root = Path(info['worktree'])
    primary = Path(v.git(root, 'worktree', 'list', '--porcelain').splitlines()[0][9:])
    if primary != root:
        receipt = v.load_json(v.installation_paths(primary, Path(info['common_dir']))['receipt'])
        if receipt and receipt['digest'] != info['release']:
            raise v.Conflict('Reconcile the primary and linked working-copy releases')


def worker(info, target, task_id, *, write):
    worker_id = info['pair']['executor_thread']
    if not worker_id or info['executor']['state'] != 'selected':
        raise v.Conflict('Resolve the selected executor before sending work')
    other = v.status(target, worker_id)
    if (not other['installed'] or other['role'] != 'executor' or other['pair'] != info['pair']
            or other['common_dir'] != info['common_dir'] or other['release'] != info['release']
            or other['executor'] != info['executor'] or not os.access(target, os.R_OK | os.X_OK)):
        raise v.Conflict('Reconcile the assigned checkout, release, access and executor')
    if write:
        check_write(info, task_id, other['worktree'])


def check_write(info, task_id, target):
    if not os.access(target, os.W_OK | os.X_OK):
        raise v.Conflict('Assigned working copy is not writable')
    if info['lanes']:
        claim = v.load_json(Path(info['common_dir'])/'vibestack/write-claim.json') or {}
        if (claim.get('state') != 'held' or claim.get('worktree') != target
                or claim.get('task_id') != task_id or claim.get('main_thread') != info['pair']['main_thread']
                or claim.get('scope') != info['session'].get('scope')):
            raise v.Conflict('Acquire or reconcile this task’s write claim before editing')


def inspect(info, path, ledger, task_id=None, *, probe=False, expected=None, write=False):
    import scratch
    release(info, expected)
    common, session = path.parents[2], path.stem
    state, rows = info['session'], ledger['tasks']
    root = path.parent if path.parent.exists() else path.parent.parent
    folder = task_store.directory(path)
    probe_directory(root, probe)
    if folder.exists():
        probe_directory(folder, probe)
    if task_id and task_id not in rows:
        raise v.Conflict('Register the requested commitment before dependent work')
    if write:
        if not task_id or state['mode'] != 'build' or not state.get('scope') or rows[task_id]['state'] != 'open':
            raise v.Conflict('Editing needs an open task and authorized build')
        check_write(info, task_id, info['worktree'])
    holds, notices = [], []
    failure = state.get('registration_failure')
    if failure and failure['task_id'] not in rows:
        holds.append('Retry registration for ' + failure['task_id'] + ' before dependent work')
    checkpoint = state.get('checkpoint', {})
    if checkpoint and checkpoint['phase'] not in ('complete','suspended'):
        if checkpoint['task_id'] not in rows:
            notices.append('Reconcile the unregistered checkpoint before continuing it')
        elif checkpoint['worktree'] != info['worktree'] or checkpoint.get('needs_reconciliation'):
            notices.append('Reconcile the saved working copy or changed scope')
    mapping = info['documentation']['path']
    if mapping:
        if not isinstance(v.load_json(Path(mapping)), dict):
            raise v.Conflict('Documentation mapping is unreadable')
    docs, scheduled = [], []
    for key, row in rows.items():
        if any(doc['state'] not in ('published','not_needed') for doc in row['documents'].values()):
            docs.append(key)
        if (row.get('acceptance') or {}).get('mode') == 'scheduled' or 'delivery_date' in row.get('requirements', {}):
            check = row.get('outcome_check') or {}
            cycle = (row.get('acceptance') or {}).get('checks', {}).get('first_cycle')
            if (check.get('verdict') != 'yes' or verification.gaps(row, check)
                    or (cycle is not None and cycle.get('status') != 'verified')):
                scheduled.append(key)
    if docs and not mapping:
        notices.append('Confirm the documentation destination for pending work')
    if scheduled:
        notices.append('Verify destination and local date for ' + ', '.join(scheduled[:3]))
    cleanup_pending = []
    store = scratch.configured_store(common, session)
    if store:
        store._root()
        namespace = scratch.namespace(common, session)
        for key, row in rows.items():
            if row['state'] in ('cancelled','done') and (store.root / 'state' / namespace / (key + '.json')).exists():
                try:
                    if store.retention(namespace, key) == 'undecided':
                        cleanup_pending.append(key)
                except (OSError, UnsafeStoreError, ValueError):
                    cleanup_pending.append(key)
        if cleanup_pending:
            notices.append('Check protected scratch for ' + ', '.join(cleanup_pending[:3]))
        if not os.access(store.root / 'tasks', os.W_OK | os.X_OK):
            raise v.Conflict('Managed scratch is inaccessible')
    current = task_id or checkpoint.get('task_id')
    packet = (rows.get(current) or {}).get('packet')
    if packet and packet['state'] in ('pending','sent','running','uncertain'):
        worker(info, packet['worktree'], current, write=packet.get('access','edit') == 'edit')
    return dict(status='hold' if holds else 'ready', holds=holds, notices=notices,
                release=info['release'], version=ledger['version'], writable='probed' if probe else 'permissions',
                documentation='mapped' if mapping else 'unmapped', pending_documents=docs,
                scheduled_unverified=scheduled, cleanup_pending=cleanup_pending, cleanup='enrolled' if store else 'optional',
                grants_authority=False)


def require(info, path, ledger, task_id=None, *, write=False):
    result = inspect(info, path, ledger, task_id, probe=True, write=write)
    if result['holds']:
        raise v.Conflict(result['holds'][0])


def health(project, session, task_id=None, *, expected=None, probe=False, write=False):
    try:
        import workflow
        _, _, path, info = workflow.location(project, session)
        current = task_id or info['session'].get('checkpoint', {}).get('task_id')
        ledger = task_store.load(path, active=True, include=current)
        return inspect(info, path, ledger, task_id, probe=probe, expected=expected, write=write)
    except ERRORS as exc:
        return dict(status='hold', holds=[str(exc)[:300]], notices=[], grants_authority=False)


@contextmanager
def guard_registration(info, path, operation, *, loading=False):
    """Keep the prior checkpoint intact. A failed registration never grants scope."""
    state = info['session']
    if operation.get('action') != 'add' or state['mode'] != 'build':
        yield
        return
    key = v.checked_id(operation.get('task_id'), 'task ID')
    target = v.session_path(path.parents[2], path.stem)
    prior = state.get('registration_failure')
    try:
        yield
    except ERRORS as exc:
        if not prior or prior['task_id'] == key:
            state['registration_failure'] = dict(task_id=key, scope=state.get('scope'),
                   objective=str(operation.get('objective',''))[:2000], error=str(exc)[:300])
            try:
                v.write_session(target, state)
            except ERRORS:
                raise v.Conflict('Registration and recovery write failed. Stop dependent work: ' + str(exc)) from exc
        raise
    if not loading and prior and prior['task_id'] == key:
        state.pop('registration_failure')
        try:
            v.write_session(target, state)
        except ERRORS:
            # The registration already committed. Never signal a failed CAS or retry it.
            pass

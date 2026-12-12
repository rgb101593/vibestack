#!/usr/bin/env python3
"""Opt-in per-task scratch for registered Vibestack lanes."""
import argparse
from contextlib import ExitStack
import json
import os
from datetime import datetime
from itertools import chain
from pathlib import Path
import re
import tempfile
import time
import subprocess
import sys
import vibestack as v
import workflow as w
from scratch_store import Store, UnsafeStoreError, RETENTION_SECONDS
from cleanup_host import read_settings, namespace_for


namespace = namespace_for


def configured_store(common, main, require_enrollment=True):
    try:
        settings = read_settings()
    except FileNotFoundError:
        return None
    if require_enrollment and main not in settings['projects'].get(str(common), []):
        return None
    return Store(settings['root'])


def prepare(common, main, task):
    """Called under the project lock for a substantive authorized route."""
    store = configured_store(common, main)
    if store is None:
        return None
    ns = namespace(common, main)
    try:
        return store.ensure_open(ns, task)
    except FileNotFoundError:
        return store.open_task(ns, task)


def outside_candidates(root, task_id, since):
    # A filename is only a lead. Never move, tag or delete outside the store.
    names = subprocess.check_output(['git', '-C', str(root), 'ls-files', '--others',
                                     '--exclude-standard', '-z']).split(b'\0')
    paths = (root / os.fsdecode(name) for name in names if name)
    temporary = Path(tempfile.gettempdir())
    hints = re.compile(r'^(?:tmp|temp|scratch|probe|debug|vibestack|vibeon)[-_.]|\.(?:tmp|bak|log)$', re.I)
    matches = []
    keys = (task_id,) if isinstance(task_id, str) else tuple(task_id)
    for path in chain(paths, temporary.iterdir()):
        if not any(key in path.name for key in keys) and (path.parent == temporary or not hints.search(path.name)):
            continue
        try:
            st = path.lstat()
        except FileNotFoundError:
            continue
        if st.st_uid == os.getuid() and st.st_mtime >= since and not path.is_symlink():
            matches.append(str(path))
            if len(matches) >= 25:
                break
    return matches


def review(project, session, task_id=None, approved_digest=None):
    root, common, _ = v.identify(project)
    with v.locked(common):
        tasks = w.read(project, session)['tasks']
        store = configured_store(common, session)
        if store is None:
            raise v.Conflict('Scratch is not enrolled for this Main')
        ns = namespace(common, session)
        if task_id:
            v.checked_id(task_id, 'task ID')
        if approved_digest is not None:
            if not task_id or task_id not in tasks or w.pending_packet(tasks[task_id]):
                raise v.Conflict('Migration needs one reviewed commitment with no outstanding worker')
            return store.review(ns, task_id, approved_digest=approved_digest)
        rows = []
        for key, task in tasks.items():
            if task_id and key != task_id:
                continue
            try:
                row = store.review(ns, key)
            except FileNotFoundError:
                continue
            except (OSError, UnsafeStoreError, ValueError) as exc:
                rows.append({'task': key, 'protected': str(exc)})
                continue
            last = max((datetime.fromisoformat(e['at']).timestamp() for e in task['history']), default=0)
            dependencies = []
            if w.pending_packet(task):
                dependencies.append('worker')
            if any(d['state'] not in ('published', 'not_needed') for d in task['documents'].values()):
                dependencies.append('documentation')
            idle = time.time() - max(last, row['latest_change']) >= RETENTION_SECONDS
            if row['kept']:
                action = 'kept'
            elif row['closed_at'] is not None and row['categories']['copies']['files'] and not row['copies_verified_at']:
                action = 'verify_copies'
            elif row['closed_at'] is not None:
                action = 'check_retention'
            elif task['state'] in ('done', 'cancelled'):
                action = 'confirm_outputs'
            elif dependencies or task['state'] == 'blocked':
                action = 'check_dependency'
            else:
                action = 'review_inactive' if idle else 'open'
            rows.append({**row, 'state': task['state'], 'idle_seven_days': idle,
                         'dependencies': dependencies, 'next': action})
        since = time.time() - RETENTION_SECONDS
        if task_id and task_id in tasks:
            since = tasks[task_id].get('started_at', since)
        return {'tasks': rows, 'outside_review_only': outside_candidates(root, task_id or tasks, since)}


def disarm(common, main, task):
    store = configured_store(common, main, require_enrollment=False)
    if store is not None:
        try:
            store.ensure_open(namespace(common, main), task)
        except FileNotFoundError:
            pass  # A legacy task has no allocation; never create one here.


def assert_idle(common, main, task):
    store = configured_store(common, main, require_enrollment=False)
    if store is not None:
        try:
            store.assert_idle(namespace(common, main), task)
        except FileNotFoundError:
            pass


def arm(common, main, task):
    store = configured_store(common, main)
    if store is not None:
        try:
            return store.finish(namespace(common, main), task)
        except FileNotFoundError:
            pass


def retention(common, main, task):
    store = configured_store(common, main, require_enrollment=False)
    return store.retention(namespace(common, main), task) if store else 'absent'


def verify_copies(project, session, task_id, destination):
    _, common, _ = v.identify(project)
    with v.locked(common):
        task = w.read(project, session)['tasks'].get(v.checked_id(task_id, 'task ID'))
        store = configured_store(common, session)
        if (not store or not task or task['state'] not in ('done', 'cancelled')
                or not task.get('scratch_confirmation') or w.pending_packet(task)
                or any(d['state'] not in ('published', 'not_needed') for d in task['documents'].values())):
            raise v.Conflict('Only Main can verify copies for an enrolled, settled task')
        return store.verify_copies(namespace(common, session), task_id, destination)


def access(project, session, task_id, action, argv=None):
    root, common, _ = v.identify(project)
    v.validate_parent_paths(root, common)
    v.checked_id(task_id, 'task ID')
    with ExitStack() as stack:
        with v.locked(common):
            info = v.status(project, session)
            if not info['installed'] or info['role'] not in ('main', 'executor'):
                raise v.Conflict('Only a registered Main or assigned executor may use scratch')
            main = info['pair']['main_thread']
            ledger = w.read(project, main)
            task = ledger['tasks'].get(task_id)
            if not task or (task['state'] not in ('open', 'blocked') and not (info['role'] == 'main' and action in ('keep', 'release') and task['state'] in ('done', 'cancelled'))):
                raise v.Conflict('Scratch requires an active commitment, or completed task for retention')
            if info['role'] == 'main':
                main_info = info
                if action in ('allocate', 'run') and (main_info['session']['mode'] != 'build' or not main_info['session']['scope']):
                    raise v.Conflict('Scratch requires current authorized build scope')
            else:
                packet = task.get('packet')
                if not packet or packet['thread_id'] != session or packet['worktree'] != str(root) or packet['state'] not in ('sent', 'running') or not packet.get('delivery_evidence'):
                    raise v.Conflict('Executor scratch requires its current assigned packet')
                if action in ('allocate', 'keep', 'release'):
                    raise v.Conflict('Only Main manages scratch allocation and retention')
                main_info = v.status(project, main)
                from recovery import worker_may_continue
                if not worker_may_continue(main_info, ledger, task_id):
                    raise v.Conflict('Executor scratch requires current Main build scope and packet')
            store = configured_store(common, main)
            if store is None:
                raise v.Conflict('Scratch is not enrolled for this Main')
            ns = namespace(common, main)
            if action == 'allocate':
                try:
                    path = store.ensure_open(ns, task_id)
                except FileNotFoundError:
                    path = store.open_task(ns, task_id)
            elif action == 'run':
                if not argv:
                    raise v.Conflict('Provide a command to run')
                store.ensure_open(ns, task_id)
                path = stack.enter_context(store.lease(ns, task_id))
            elif action in ('keep', 'release'):
                getattr(store, action)(ns, task_id)
                path = None
            else:
                raise v.Conflict('Unknown scratch action')
            # Any new writing invalidates an earlier durability confirmation.
            if action != 'keep' and task.pop('scratch_confirmation', None) is not None:
                ledger['version'] += 1
                _, _, ledger_path, _ = w.location(project, main)
                v.atomic_write(ledger_path, v.encoded(ledger))
        if action in ('keep', 'release'):
            return {'task_id': task_id, 'state': action}
        if action == 'run':
            return store.run_in(path, argv, store.areas(ns, task_id)).returncode
        return {'task_id': task_id, 'path': str(path), 'areas': store.areas(ns, task_id)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('allocate', 'run', 'keep', 'release', 'review', 'migrate', 'verify-copies'))
    p.add_argument('--project', required=True)
    p.add_argument('--session', required=True)
    p.add_argument('--task')
    p.add_argument('--approved-digest')
    p.add_argument('--destination', help='Absolute local folder holding durable matches for copies/')
    a, command = p.parse_known_args()
    try:
        if command[:1] == ['--']:
            command = command[1:]
        if a.action != 'run' and command:
            raise v.Conflict('Unexpected command arguments')
        if not a.task and a.action != 'review':
            raise v.Conflict('Provide --task')
        if a.action == 'migrate' and not a.approved_digest:
            raise v.Conflict('Provide the reviewed --approved-digest')
        if a.action != 'migrate' and a.approved_digest:
            raise v.Conflict('Only migrate accepts an approved digest')
        if (a.action == 'verify-copies') != bool(a.destination):
            raise v.Conflict('Use --destination only with verify-copies')
        if a.action == 'verify-copies':
            out = verify_copies(a.project, a.session, a.task, a.destination)
        elif a.action in ('review', 'migrate'):
            out = review(a.project, a.session, a.task, a.approved_digest)
        else:
            out = access(a.project, a.session, a.task, a.action, command)
        if a.action == 'run':
            return out
        print(json.dumps(out)); return 0
    except (v.Conflict, OSError, ValueError, TypeError, KeyError, UnsafeStoreError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr); return 1


if __name__ == '__main__':
    raise SystemExit(main())

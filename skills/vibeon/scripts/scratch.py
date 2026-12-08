#!/usr/bin/env python3
"""Opt-in per-task scratch for registered Vibestack lanes."""
import argparse
from contextlib import ExitStack
import json
import subprocess
import sys
import vibestack as v
import workflow as w
from scratch_store import Store, UnsafeStoreError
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
            store.close(namespace(common, main), task)
        except FileNotFoundError:
            pass


def retention(common, main, task):
    store = configured_store(common, main, require_enrollment=False)
    return store.retention(namespace(common, main), task) if store else 'absent'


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
                if main_info['session']['mode'] != 'build' or not main_info['session']['scope']:
                    raise v.Conflict('Executor scratch requires current Main build scope')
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
            return subprocess.run(argv, cwd=path, check=False).returncode
        return {'task_id': task_id, 'path': str(path)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('allocate', 'run', 'keep', 'release'))
    p.add_argument('--project', required=True)
    p.add_argument('--session', required=True)
    p.add_argument('--task', required=True)
    a, command = p.parse_known_args()
    try:
        if command[:1] == ['--']:
            command = command[1:]
        if a.action != 'run' and command:
            raise v.Conflict('Unexpected command arguments')
        out = access(a.project, a.session, a.task, a.action, command)
        if a.action == 'run':
            return out
        print(json.dumps(out)); return 0
    except (v.Conflict, OSError, ValueError, TypeError, KeyError, UnsafeStoreError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr); return 1


if __name__ == '__main__':
    raise SystemExit(main())

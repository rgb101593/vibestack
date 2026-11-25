#!/usr/bin/env python3
"""Durable executor-creation attempts; native chat operations remain with Main."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import uuid

import vibestack as v


def evidence(value):
    if not isinstance(value, str) or not value.strip() or len(value.encode()) > 2000 or any(ord(c) < 32 for c in value):
        raise v.Conflict('A concise authority or native observation reference is required')
    return value


def setup(project, session):
    root, common, _ = v.identify(project)
    v.checked_id(session, 'session ID')
    v.validate_parent_paths(root, common)
    info = v.status(project, session)
    if not info['installed'] or info['integrity'] != 'valid':
        raise v.Conflict('A valid project installation is required')
    pair = info['pair']
    if not isinstance(pair, dict) or pair.get('main_thread') != session:
        raise v.Conflict('Only the registered Main can manage executor setup')
    return root, common, info, v.lane_state_path(common, session, 'executor-setup.json')


def read_attempt(path):
    attempt = v.load_json(path)
    if attempt is not None:
        try:
            if attempt['state'] not in ('pending', 'bound'):
                raise ValueError()
            v.checked_id(attempt['attempt_id'], 'creation attempt')
            v.checked_id(attempt['main_thread'], 'Main')
            v.checked_id(attempt['host'], 'host')
            v.validate_executor(attempt['choice'])
            evidence(attempt['authority'])
            if not Path(attempt['working_copy']).is_absolute():
                raise ValueError()
        except (KeyError, TypeError, ValueError):
            raise v.Conflict('Invalid executor setup record') from None
    return attempt


def prepare(project, session, authority):
    _, common, _ = v.identify(project)
    with v.locked(common):
        root, common, info, path = setup(project, session)
        if info['pair']['executor_thread']:
            return {'action': 'reuse', 'executor_thread': info['pair']['executor_thread'], 'create_allowed': False}
        if info['session']['mode'] != 'build' or not info['session'].get('scope'):
            raise v.Conflict('Executor creation requires an explicitly authorized build scope')
        if info['executor']['state'] != 'selected':
            raise v.Conflict('Ask for the executor model and effort before creation')
        attempt = read_attempt(path)
        if attempt is not None:
            return {'action': 'reconcile', 'attempt': attempt, 'create_allowed': False}
        attempt = {'attempt_id': uuid.uuid4().hex, 'state': 'pending',
                   'main_thread': session, 'host': info['pair']['host'],
                   'working_copy': str(root), 'source_revision': info['head'],
                   'choice': {k: info['executor'][k] for k in ('model', 'thinking')},
                   'authority': evidence(authority), 'scope': info['session']['scope'],
                   'created_at': datetime.now(timezone.utc).isoformat(), 'client_thread_id': None}
        v.atomic_write(path, v.encoded(attempt))
        return {'action': 'create', 'attempt': attempt, 'create_allowed': True}


def observe(project, session, attempt_id, receipt):
    _, common, _ = v.identify(project)
    with v.locked(common):
        root, common, info, path = setup(project, session)
        attempt = read_attempt(path)
        if not attempt or attempt['attempt_id'] != attempt_id or attempt['main_thread'] != session:
            raise v.Conflict('Creation attempt does not match')
        if not isinstance(receipt, dict) or set(receipt) not in (
                {'client_thread_id', 'evidence'}, {'thread_id', 'host', 'cwd', 'evidence'}):
            raise v.Conflict('Supply a queued result or a verified native thread identity')
        evidence(receipt['evidence'])
        if 'client_thread_id' in receipt:
            v.checked_id(receipt['client_thread_id'], 'queued thread')
            if attempt['state'] != 'pending' or attempt['client_thread_id'] not in (None, receipt['client_thread_id']):
                raise v.Conflict('Queued creation identity conflicts')
            attempt['client_thread_id'] = receipt['client_thread_id']
            attempt['observation'] = receipt['evidence']
            v.atomic_write(path, v.encoded(attempt))
            return {'action': 'reconcile', 'attempt': attempt, 'create_allowed': False}
        worker = v.checked_id(receipt['thread_id'], 'executor thread')
        if worker == session or receipt['host'] != attempt['host']:
            raise v.Conflict('Executor host or identity conflicts')
        observed_root, observed_common, _ = v.identify(receipt['cwd'])
        if observed_common != common or str(observed_root) != attempt['working_copy']:
            raise v.Conflict('Executor working copy differs from the requested project')
        pair = info['pair']
        if pair['executor_thread'] not in (None, worker) or attempt.get('executor_thread', worker) != worker:
            raise v.Conflict('An existing executor cannot be replaced by this result')
        registry = v.read_lanes(common)
        if registry:
            for row in registry['lanes'].values():
                if worker == row['main_thread'] or (row['main_thread'] != session and worker == row['executor_thread']):
                    raise v.Conflict('Executor identity belongs to another lane')
        # Save the known result before binding. After interruption, the same observation
        # can finish binding even if Main has since returned to planning or off.
        attempt.update(state='bound', executor_thread=worker, observation=receipt['evidence'])
        v.atomic_write(path, v.encoded(attempt))
        v.bind_pair(common, session, {**pair, 'executor_thread': worker})
        return {'action': 'bound', 'executor_thread': worker, 'create_allowed': False,
                'dispatch_allowed': False, 'note': 'Recheck current task authority before dispatch'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('prepare', 'observe'):
        p = sub.add_parser(name); p.add_argument('--project', required=True); p.add_argument('--session', required=True)
    sub.choices['prepare'].add_argument('--authority', required=True)
    sub.choices['observe'].add_argument('--attempt', required=True)
    sub.choices['observe'].add_argument('--input', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'prepare': result = prepare(args.project, args.session, args.authority)
        else: result = observe(args.project, args.session, args.attempt, v.load_json(Path(args.input)))
        print(json.dumps(result)); return 0
    except (v.Conflict, OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr); return 1


if __name__ == '__main__':
    raise SystemExit(main())

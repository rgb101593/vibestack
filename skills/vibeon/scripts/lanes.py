#!/usr/bin/env python3
"""Separate project chat pairs and one cooperative write claim for shared code."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import uuid

import vibestack as v


def configure(project, registry):
    root, common, _ = v.identify(project)
    registry = v.validate_lanes(registry)
    if registry is None: raise v.Conflict('A lane registry is required')
    with v.locked(common):
        v.validate_parent_paths(root, common)
        if not v.status(project, None)['installed']: raise v.Conflict('Install the project skill first')
        existing = v.read_lanes(common)
        if existing:
            if any(registry['lanes'].get(k) != row for k, row in existing['lanes'].items()):
                raise v.Conflict('Existing lane pairing or model choice would change')
        else:
            original = v.load_json(common / 'vibestack/pair.json')
            choice = v.load_json(common / 'vibestack/executor.json')
            preserved = [row for row in registry['lanes'].values()
                         if {k: row[k] for k in ('main_thread', 'executor_thread', 'host')} == original]
            if len(preserved) != 1 or preserved[0]['executor'] != choice:
                raise v.Conflict('Existing pairing and executor choice must be preserved')
            if (common / 'vibestack/executor-setup.json').exists():
                raise v.Conflict('Reconcile existing executor creation before enabling lanes')
        v.atomic_write(common / 'vibestack/lanes.json', v.encoded(registry))
    return {'result': 'configured', 'lanes': list(registry['lanes']), 'activated': False}


def owner(project, session):
    root, common, head = v.identify(project)
    info = v.status(project, session)
    if not info['installed'] or not info['lane'] or info['role'] != 'main':
        raise v.Conflict('Only a registered lane Main can manage the project write claim')
    return root, common, head, info


def claim(project, session, task_id):
    v.checked_id(task_id, 'task ID')
    _, common, _ = v.identify(project)
    with v.locked(common):
        root, common, head, info = owner(project, session)
        if info['session']['mode'] != 'build' or not info['session'].get('scope'):
            raise v.Conflict('A write claim requires an authorized build scope')
        path = common / 'vibestack/write-claim.json'
        old = v.load_json(path)
        if old and old.get('state') == 'held':
            same = old.get('main_thread') == session and old.get('task_id') == task_id and old.get('worktree') == str(root)
            return {'result': 'owned' if same else 'busy', 'claim': old, 'may_write': same}
        if old and old.get('state') != 'released': raise v.Conflict('Invalid project write claim')
        current = {'token': uuid.uuid4().hex, 'state': 'held', 'main_thread': session,
                   'lane': info['lane'], 'task_id': task_id, 'worktree': str(root),
                   'source_revision': head, 'scope': info['session']['scope'],
                   'at': datetime.now(timezone.utc).isoformat()}
        v.atomic_write(path, v.encoded(current))
        return {'result': 'claimed', 'claim': current, 'may_write': True}


def release(project, session, token, evidence):
    v.checked_id(token, 'claim token')
    if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 2000 or any(ord(c) < 32 for c in evidence):
        raise v.Conflict('A concise reconciliation and verification reference is required')
    _, common, _ = v.identify(project)
    with v.locked(common):
        _, common, _, _ = owner(project, session)
        path = common / 'vibestack/write-claim.json'; current = v.load_json(path)
        if not current or current.get('main_thread') != session or current.get('token') != token:
            raise v.Conflict('Only the owning Main can release this exact claim')
        if current.get('state') == 'released': return {'result': 'already_released'}
        if current.get('state') != 'held': raise v.Conflict('Invalid project write claim')
        current.update(state='released', evidence=evidence, released_at=datetime.now(timezone.utc).isoformat())
        history = common / 'vibestack/write-history'
        if history.is_symlink(): raise v.Conflict('Unsafe write history directory')
        v.atomic_write(history / (token + '.json'), v.encoded(current))
        v.atomic_write(path, v.encoded(current))
        return {'result': 'released', 'lane': current['lane']}


def check(project, session, token, task_id):
    root, common, _ = v.identify(project)
    info = v.status(project, session)
    current = v.load_json(common / 'vibestack/write-claim.json')
    valid = bool(info['installed'] and info['lane'] and info['pair'] and current
                 and current.get('state') == 'held' and current.get('token') == token
                 and current.get('task_id') == task_id and current.get('worktree') == str(root)
                 and current.get('main_thread') == info['pair']['main_thread'])
    return {'may_write': valid, 'lane': info['lane'], 'note': 'Check actual task authority as well; a claim is not permission'}


def main():
    parser = argparse.ArgumentParser(description=__doc__); sub = parser.add_subparsers(dest='command', required=True)
    for name in ('configure', 'claim', 'release', 'check'):
        p = sub.add_parser(name); p.add_argument('--project', required=True)
        if name != 'configure': p.add_argument('--session', required=True)
    sub.choices['configure'].add_argument('--input', required=True)
    sub.choices['claim'].add_argument('--task', required=True)
    sub.choices['release'].add_argument('--token', required=True);sub.choices['release'].add_argument('--evidence', required=True)
    sub.choices['check'].add_argument('--token', required=True);sub.choices['check'].add_argument('--task', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'configure': result = configure(args.project, v.load_json(Path(args.input)))
        elif args.command == 'claim': result = claim(args.project, args.session, args.task)
        elif args.command == 'check': result = check(args.project, args.session, args.token, args.task)
        else: result = release(args.project, args.session, args.token, args.evidence)
        print(json.dumps(result)); return 0
    except (v.Conflict, OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr); return 1


if __name__ == '__main__':
    raise SystemExit(main())

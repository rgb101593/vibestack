#!/usr/bin/env python3
"""Version-bound reconciliation receipts, never activation or dispatch."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import vibestack as v
import workflow as w


def inspect(project, session):
    info = v.status(project, session)
    if not info['installed'] or info['role'] not in ('main', 'executor'):
        raise v.Conflict('Reconciliation requires a valid registered installation')
    main = info['pair']['main_thread']
    ledger = w.read(project, main, active=True)
    state = info['session']
    assignments = [{'task_id': key, 'task_state': row['state'], 'objective': row['objective'], 'packet': row['packet']}
                   for key, row in ledger['tasks'].items()
                   if row.get('packet') and row['packet']['thread_id'] == session
                   and row['packet']['state'] in ('pending', 'sent', 'uncertain', 'running', 'returned')] if info['role'] == 'executor' else []
    snapshot = {'release': info['release'], 'worktree': info['worktree'],
                'revision': info['head'], 'session': session, 'role': info['role'],
                'pair': info['pair'], 'executor': info['executor'], 'dispatch_preference': info['dispatch_preference'],
                'documentation': info['documentation'], 'state': state,
                'ledger_version': ledger['version'], 'registered_assignments': assignments}
    mapping = info['documentation'].get('path')
    snapshot['documentation_sha256'] = v.file_hash(v.read_regular(Path(mapping))) if mapping else None
    token = v.file_hash(v.encoded(snapshot))
    path = Path(info['common_dir'])/'vibestack/adoption'/(v.checked_id(session, 'session')+'.json')
    v.validate_parent_paths(Path(info['worktree']), Path(info['common_dir']))
    receipt = v.load_json(path)
    return {'installed_release': info['release'], 'acknowledged_release': receipt.get('release') if receipt else None,
            'state': 'acknowledged' if receipt and receipt.get('token') == token else 'reconciliation_required',
            'token': token, 'snapshot': snapshot, 'commitments': w.summary(project, main),
            'assignment_rule': 'Current registered assignment takes precedence over stale checkpoint or historical work; reconcile it with the actual packet and latest authority before acting.' if info['role'] == 'executor' else None,
            'receipt_path': str(path), 'native_hook_delivery': 'not_proven_by_receipt',
            'grants_authority': False}


def acknowledge(project, session, token, evidence):
    if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 2000:
        raise v.Conflict('Provide a bounded reference to the actual reconciliation')
    root, common, _ = v.identify(project)
    with v.locked(common):
        current = inspect(project, session)
        if token != current['token']:
            raise v.Conflict('State changed; inspect and reconcile again')
        receipt = {'release': current['installed_release'], 'token': token,
                   'worktree': str(root), 'session': session, 'evidence': evidence,
                   'recorded_at': datetime.now(timezone.utc).isoformat()}
        v.atomic_write(Path(current['receipt_path']), v.encoded(receipt))
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('inspect', 'acknowledge'))
    p.add_argument('--project', required=True); p.add_argument('--session', required=True)
    p.add_argument('--token'); p.add_argument('--evidence')
    a = p.parse_args()
    try:
        result = inspect(a.project, a.session) if a.action == 'inspect' else acknowledge(a.project, a.session, a.token, a.evidence)
        print(json.dumps(result)); return 0
    except (v.Conflict, OSError, ValueError, KeyError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr); return 1


if __name__ == '__main__': raise SystemExit(main())

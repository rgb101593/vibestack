#!/usr/bin/env python3
"""Bounded task checkpoints and opt-in, project-local Codex recovery hooks."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import sys

import vibestack as v
import routing
import time

PHASES = ('in_progress', 'waiting_executor', 'review', 'ready_to_report', 'complete')
FIELDS = {'task_id', 'objective', 'phase', 'completed', 'next_action', 'evidence', 'executor'}


def bounded_text(value, maximum=2000, empty=False):
    if not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip()):
        raise v.Conflict('Checkpoint text is missing or too long')
    return value


def validate_task(task):
    if not isinstance(task, dict) or set(task) != FIELDS:
        raise v.Conflict('Checkpoint fields are incomplete or unexpected')
    v.checked_id(task['task_id'], 'task ID')
    bounded_text(task['objective']); bounded_text(task['next_action'], empty=True)
    if task['phase'] not in PHASES:
        raise v.Conflict('Invalid checkpoint phase')
    for key in ('completed', 'evidence'):
        if not isinstance(task[key], list) or len(task[key]) > 12:
            raise v.Conflict('Checkpoint list is too large')
        for item in task[key]: bounded_text(item, 600)
    executor = task['executor']
    if executor is not None:
        if not isinstance(executor, dict) or set(executor) != {'packet_id', 'thread_id', 'status'}:
            raise v.Conflict('Invalid executor checkpoint')
        for key in ('packet_id', 'thread_id'): v.checked_id(executor[key], key)
        if executor['status'] not in ('pending', 'sent', 'uncertain', 'running', 'returned'):
            raise v.Conflict('Invalid executor status')
    if task['phase'] == 'waiting_executor' and executor is None:
        raise v.Conflict('Waiting requires the existing assignment identity')
    if task['phase'] in ('review', 'ready_to_report', 'complete') and not task['evidence']:
        raise v.Conflict('Review and completion require evidence references')
    if len(v.encoded(task)) > 12000:
        raise v.Conflict('Checkpoint exceeds 12 KB')


def save(project, session, task, expected_version, replace_task=False, *,
         stop_when=None, failed_repair=None, progress=None):
    validate_task(task)
    root, common, head = v.identify(project)
    with v.locked(common):
        v.validate_parent_paths(root, common)
        installed = v.status(project, session)
        if not installed['installed'] or installed['integrity'] != 'valid':
            raise v.Conflict('A valid installation is required')
        state = installed['session']
        if state['mode'] == 'off':
            raise v.Conflict('Activate this session before recording a task')
        prior = state.get('checkpoint', {})
        version = prior.get('version', 0)
        if type(expected_version) is not int or expected_version != version:
            raise v.Conflict('Checkpoint changed; reconcile before writing')
        if prior and prior['task_id'] != task['task_id'] and prior['phase'] not in ('complete', 'suspended') and not replace_task:
            raise v.Conflict('Unfinished task exists; reconcile or explicitly replace it after user steering')
        checkpoint = {**task, 'version': version + 1, 'worktree': str(root), 'project_revision': head,
                      'saved_scope': state.get('scope'), 'saved_work_style': 'project',
                      'recorded_at': datetime.now(timezone.utc).isoformat()}
        same = (prior.get('task_id') == task['task_id'] and prior.get('worktree') == str(root)
                and prior.get('saved_scope') == state.get('scope') and not prior.get('needs_reconciliation')
                and prior.get('phase') not in ('suspended', 'complete'))
        persistent = prior.get('persistent') if same else None
        if stop_when is not None or failed_repair is not None or progress is not None:
            from workflow import read
            if installed['role'] != 'main' or state['mode'] != 'build' or not state.get('scope'):
                raise v.Conflict('Persistent requires the registered Main and an authorized build')
            current = read(project, session, active=True)['tasks'].get(task['task_id'])
            if not current or current['state'] != 'open' or task['phase'] not in ('in_progress', 'waiting_executor', 'review'):
                raise v.Conflict('Record persistence on the open commitment before closeout')
            if stop_when is not None:
                persistent = {**(persistent or {'failed_repairs': []}), 'stop_when': bounded_text(stop_when, 300)}
            if not persistent or (failed_repair is not None and progress is not None):
                raise v.Conflict('Record the stop condition first and one repair result per update')
            if failed_repair is not None or progress is not None:
                if len(persistent['failed_repairs']) >= 2:
                    raise v.Conflict('Repair limit reached. Stop and reconcile new direction first')
                if progress is not None:
                    persistent = {**persistent, 'failed_repairs': [], 'progress': bounded_text(progress, 300)}
                else:
                    persistent = {**persistent, 'failed_repairs': persistent['failed_repairs'] + [bounded_text(failed_repair, 300)]}
        if persistent:
            checkpoint['persistent'] = persistent
        state['checkpoint'] = checkpoint
        v.write_session(v.session_path(common, session), state)
    return checkpoint


def continuation(info, tasks):
    state = info['session']
    checkpoint = state.get('checkpoint')
    if state['mode'] == 'off' or info['role'] != 'main':
        return {'action': 'none'}
    failure = state.get('registration_failure')
    if failure and failure['task_id'] not in tasks:
        return {'action': 'recover_registration', 'task_id': failure['task_id']}
    if not checkpoint or checkpoint.get('phase') == 'suspended':
        return {'action': 'reconcile_current' if state['mode'] == 'build' else 'none'}
    task_id = checkpoint['task_id']
    result = {'task_id': task_id}
    task = tasks.get(task_id)
    if task and task['state'] == 'cancelled' and routing.pending(task):
        return {**result, 'action': 'reconcile_cancelled_worker', 'jobs': routing.pending(task)}
    if task and task['state'] == 'cancelled' and task.get('packet') and task['packet']['state'] != 'reviewed':
        return {**result, 'action': 'reconcile_cancelled_worker', 'packet_id': task['packet']['packet_id']}
    if task and task['state'] in ('done', 'cancelled'):
        pending_report = (task['state'] == 'done' and checkpoint['phase'] == 'ready_to_report'
                          and checkpoint['worktree'] == info['worktree']
                          and state.get('scope') == checkpoint.get('saved_scope'))
        return {**result, 'action': 'confirm_report_delivery' if pending_report else 'none', 'state': task['state']}
    if (checkpoint.get('needs_reconciliation') or checkpoint['worktree'] != info['worktree'] or state.get('scope') != checkpoint.get('saved_scope')
            or not task):
        return {**result, 'action': 'reconcile_current'}
    persistent = checkpoint.get('persistent')
    if persistent:
        result.update(stop_when=persistent['stop_when'], failed_repairs=len(persistent['failed_repairs']))
    if task['state'] == 'blocked':
        return {**result, 'action': 'blocked' if task.get('blocker_check') else 'verify_blocker'}
    if state['mode'] != 'build':
        return {**result, 'action': 'plan_only'}
    if persistent and result['failed_repairs'] >= 2:
        return {**result, 'action': 'stop_repair_limit'}
    jobs = routing.pending(task)
    if jobs:
        route = task.get('routing') or {}
        from workflow import task_binding
        if route.get('binding') != task_binding(info):
            return {**result, 'action': 'reconcile_current', 'jobs': jobs}
        action = 'reconcile_subagents' if 'launching' in jobs.values() else 'check_subagents'
        return {**result, 'action': action, 'jobs': jobs}
    packet = task.get('packet')
    saved = checkpoint.get('executor')
    if saved and (not packet or any(saved[k] != packet[k] for k in ('packet_id', 'thread_id'))):
        return {**result, 'action': 'reconcile_current'}
    if packet:
        if packet['state'] != 'reviewed' and (packet['thread_id'] != info['pair']['executor_thread']
                or ('binding' in packet and packet['binding']['build_id'] != state.get('build_id'))):
            return {**result, 'action': 'reconcile_current'}
        result.update(packet_id=packet['packet_id'], thread_id=packet['thread_id'])
        action = {'pending': 'reconcile_delivery', 'uncertain': 'reconcile_delivery',
                  'sent': 'check_existing_worker', 'running': 'check_existing_worker',
                  'returned': 'review_return', 'reviewed': 'verify_requested_outcome'}[packet['state']]
        if packet['state'] != 'reviewed' or not task.get('outcome_check'):
            return {**result, 'action': action}
    if checkpoint['phase'] in ('complete', 'ready_to_report', 'waiting_executor', 'review'):
        return {**result, 'action': 'verify_and_reconcile_closeout'}
    return {**result, 'action': 'continue', 'next_action': checkpoint['next_action'][:250]}


def resume_next(project, session):
    from workflow import read
    info = v.status(project, session)
    if not info['installed'] or info['role'] != 'main' or info['session']['mode'] == 'off':
        return {'action': 'none'}
    import workflow_health
    check = workflow_health.health(project, session)
    if check['status'] == 'hold':
        return {'action': 'health_hold', 'reason': check['holds'][0]}
    return continuation(info, read(project, session, active=True)['tasks'])


def worker_may_continue(info, ledger, task_id):
    """Check Main's current task even when the worker is in a different linked copy."""
    from workflow import task_binding
    packet = ledger['tasks'][task_id]['packet']
    if not packet or not packet.get('delivery_evidence') or packet['state'] not in ('sent', 'running'):
        return False
    state = info['session']
    checkpoint = state.get('checkpoint') or {}
    if state['mode'] != 'build' or checkpoint.get('task_id') != task_id:
        return False
    import workflow_health
    try:
        workflow_health.worker(info, packet['worktree'], task_id, write=packet.get('access','edit') == 'edit')
    except workflow_health.ERRORS:
        return False
    main = {**info, 'worktree': checkpoint['worktree']}
    return (packet.get('binding') == task_binding(main) and packet.get('pair') == info['pair']
            and continuation(main, ledger['tasks'])['action'] == 'check_existing_worker')


def delivery_check(project, session, task_id, packet_id, *, timeout=12):
    """Bounded worker-side wait for Main to record actual delivery. Never resends."""
    from workflow import read, task_binding
    deadline = time.monotonic() + min(timeout, 12)
    hold = {'action': 'hold'}
    while True:
        worker = v.status(project, session)
        if not worker['installed'] or worker['role'] != 'executor':
            return hold
        main = worker['pair']['main_thread']
        ledger = read(project, main, active=True)
        task = ledger['tasks'].get(task_id) or {}
        packet = task.get('packet') or {}
        owner = v.status(project, main)
        checkpoint = owner['session'].get('checkpoint') or {}
        owner = {**owner, 'worktree': checkpoint.get('worktree')}
        if (not owner['installed'] or not packet_id or packet.get('packet_id') != packet_id
                or packet.get('thread_id') != session or packet.get('worktree') != worker['worktree']
                or packet.get('pair') != worker['pair'] or packet.get('executor') != worker['executor']
                or packet.get('binding') != task_binding(owner) or task['state'] != 'open'
                or checkpoint.get('task_id') != task_id or owner['pair'] != worker['pair']):
            return hold
        if worker_may_continue(owner, ledger, task_id):
            return {'action': 'check_assignment', 'task_id': task_id, 'packet_id': packet_id}
        if (packet.get('state') != 'pending' or packet.get('delivery_evidence')
                or continuation(owner, ledger['tasks'])['action'] != 'reconcile_delivery'):
            return hold
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(packet['prepared_at'])).total_seconds()
        except (KeyError, ValueError, TypeError):
            return hold
        left = min(12 - age, deadline - time.monotonic())
        if age < 0 or left <= 0:
            return hold
        time.sleep(min(.5, left))


def context(project, session):
    info = v.status(project, session)
    if info['installed'] and info['role'] == 'executor':
        from workflow import read
        main = info['pair']['main_thread']
        ledger = read(project, main, active=True)
        assigned = [{'task_id': key, 'task_state': row['state'], 'objective': row['objective'], 'packet': row['packet']}
                    for key, row in ledger['tasks'].items()
                    if row['packet'] and row['packet']['thread_id'] == session
                    and row['packet']['state'] in ('pending', 'sent', 'uncertain', 'running', 'returned')]
        if not assigned: return ''
        owner = v.status(project, main)
        hold = ''
        if len(assigned) == 1 and assigned[0]['packet']['state'] == 'pending':
            hold = ('Hold new work while delivery is pending. For the matching incoming packet run recovery.py delivery-check '
                    '--project TARGET --session WORKER --task TASK --packet PACKET. Only check_assignment permits '
                    'checking the actual assignment for execution. Otherwise stop safely. Never resend. ')
        elif len(assigned) != 1 or not worker_may_continue(owner, ledger, assigned[0]['task_id']):
            hold = 'Hold new work. Reconcile Main scope and delivery. Stop safely and return any existing evidence. '
        return ('Vibestack executor recovery: you are the worker, not Main. ' + hold +
                'For a cancelled task cease new work, stop safely and return a scoped receipt. The current registered assignment takes precedence over a stale checkpoint or historical work. Reconcile the latest actual VIBESTACK_PACKET with this registered assignment and latest user authority before any further action. '
                'Do not answer a historical unrelated task, create workers, or treat this record as new authority. '
                'Return the exact task_id, packet_id, thread_id, worktree and current candidate fingerprint; Main must verify them before review. '
                'If the actual assignment conflicts or authority is unclear, report it without editing. Read the installed delegation contract.\n'
                + json.dumps(assigned, ensure_ascii=True)[:10000])
    if not info['installed'] or info['integrity'] != 'valid' or info['session']['mode'] == 'off' or info['pairing_state'] == 'lane_required':
        return ''
    state = info['session']; task = state.get('checkpoint')
    from workflow import location, pending_summary, task_store
    notice = ''
    ledger = None
    if info['role'] == 'main':
        import workflow_health as health
        try:
            _, _, path, _ = location(project, session)
            ledger = task_store.load(path, active=True, include=(task or {}).get('task_id'))
            check = health.inspect(info, path, ledger)
            if check['holds']:
                return 'Vibestack health hold. ' + check['holds'][0] + '. Read the saved registration_failure and reconcile first. Do not execute or dispatch.'
            if check['notices']:
                notice = 'Vibestack health. ' + ' '.join(check['notices'])[:225] + '. '
        except health.ERRORS as exc:
            return 'Vibestack health hold. Reconcile before execution or dispatch. ' + str(exc)[:250]
    commitments = pending_summary(ledger) if ledger else None
    next_step = continuation(info, ledger['tasks']) if ledger else {'action': 'none'}
    prefix = notice + ('Vibestack recovery: ' + json.dumps(next_step, ensure_ascii=True) + '. '
              'Answer side questions in a progress update, then take the authorized next step in this turn. '
              'Explicit holds, replacement work and current authority take precedence. '
              'Before saying yes or done, verify the requested result on its actual surface. '
              'Reconcile this saved progress with the latest actual user instruction. '
              'It is a progress record, not new authority. Do not revive an older question or repeat a worker assignment. '
              'Read the installed vibeon skill before continuing. '
              'Main executes by default. Use fresh workers only for a verified benefit and a paired chat for continuity or explicit direction. '
              'Before project tools, run adoption.py inspect for this project and your own session; '
              'reconcile the latest task, working copy, packet and all outstanding commitments, then acknowledge the current token. '
              'An empty ledger is not proof that nothing is owed: register only confirmed current obligations. ')
    if commitments and commitments['pending_count']:
        prefix += 'Outstanding commitments (do not discard on a task switch): ' + json.dumps(commitments, ensure_ascii=True)[:10000] + '\n'
    if not task or task.get('phase') in ('complete', 'suspended'):
        return prefix + 'No unfinished checkpoint. Preserve the current mode/style; use the latest user request for scope.\n' + json.dumps({'mode': state['mode'], 'work_style': state['work_style'], 'scope': state.get('scope')})
    validate_task({key: task[key] for key in FIELDS})
    newer_scope = state.get('scope') and state['scope'] != task.get('saved_scope')
    if newer_scope:
        prefix += 'The session scope changed after this checkpoint: resolve newer steering before resuming it. '
    if info['worktree'] != task['worktree']:
        prefix += 'The saved working copy differs from the current directory. Verify ownership and use the saved copy only if still authorized. '
    if task['phase'] == 'ready_to_report' and not newer_scope:
        prefix += 'A final report is pending verification. Run workflow.py pre-report and inspect the requested result, actual issue and reader obligations before claiming completion. '
    if task['executor'] and task['executor']['status'] in ('sent', 'uncertain', 'running'):
        prefix += 'Check the existing executor assignment before any dispatch; uncertain delivery is not permission to resend. '
    return prefix + '\n' + json.dumps({'mode': state['mode'], 'work_style': state['work_style'], 'current_scope': state.get('scope'), 'checkpoint': task}, ensure_ascii=True)


def hook(payload, project_override=None, from_cwd=None):
    if not isinstance(payload, dict) or payload.get('hook_event_name') != 'SessionStart' or payload.get('source') not in ('startup', 'resume', 'compact'):
        return {}
    project = payload.get('cwd'); session = payload.get('session_id')
    if not isinstance(project, str) or not isinstance(session, str):
        return {}
    if project_override is not None:
        if from_cwd is None or Path(project).resolve() != Path(from_cwd).resolve(): return {}
        project = project_override
    # No scans of transcripts, other sessions, or external systems.
    value = context(project, session)
    if value and project_override is not None:
        value = 'Vibestack code and coordination project: ' + str(Path(project).resolve()) + '. The chat folder is only an entry point.\n' + value
    return {'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': value}} if value else {}


def hook_paths(root, common):
    return root / '.codex/hooks.json', common / 'vibestack/worktrees' / ('hooks-' + v.worktree_id(root) + '.json')


def configure(project, action):
    root, common, _ = v.identify(project)
    path, receipt_path = hook_paths(root, common)
    with v.locked(common):
        v.validate_parent_paths(root, common)
        if (root / '.codex').is_symlink(): raise v.Conflict('Unsafe hook directory')
        current = v.load_json(path, {})
        if not isinstance(current, dict) or not isinstance(current.get('hooks', {}), dict):
            raise v.Conflict('Existing hook configuration is invalid')
        receipt = v.load_json(receipt_path)
        if action == 'status':
            groups = current.get('hooks', {}).get('SessionStart', [])
            return {'configured': bool(receipt and receipt['group'] in groups), 'trust': 'Host review required; not inferred from files', 'path': str(path)}
        info = v.status(project, None)
        if not info['installed'] or info['integrity'] != 'valid':
            raise v.Conflict('A valid installation is required')
        group = {'matcher': '^(startup|resume|compact)$', 'hooks': [{
            'type': 'command', 'command': 'python3 -B ' + shlex.quote(str(root / '.agents/skills/vibeon/scripts/recovery.py')) + ' hook',
            'timeout': 5, 'additionalContextLimit': 4000, 'statusMessage': 'Restoring Vibestack task context'}]}
        groups = current.setdefault('hooks', {}).setdefault('SessionStart', [])
        if not isinstance(groups, list): raise v.Conflict('Invalid SessionStart hooks')
        if receipt and (groups.count(receipt['group']) != 1 or receipt['group'] != group):
            raise v.Conflict('Managed recovery hook was changed')
        if action == 'install' and receipt: return {'result': 'already_configured', 'path': str(path)}
        if action == 'remove' and not receipt: raise v.Conflict('No owned recovery hook')
        exclude = common / 'info/exclude'
        shared_path = common / 'vibestack/recovery-exclude.json'
        shared = v.load_json(shared_path)
        prior = {p: v.read_regular(p) for p in (path, receipt_path, exclude, shared_path)}
        ignore = ('\n# vibestack-recovery-hook\n/.codex/hooks.json\n').encode()
        try:
            if action == 'install':
                if group in groups: raise v.Conflict('Existing matching hook has no ownership receipt')
                groups.append(group)
                original_exclude = prior[exclude] or b''
                # Keep local host configuration out of application changes; preserve any existing ignore rule.
                added_ignore = b'' if b'/.codex/hooks.json' in original_exclude.splitlines() else ignore
                if shared is not None and shared['ignore'].encode() not in original_exclude:
                    raise v.Conflict('Shared recovery ignore block was changed')
                v.atomic_write(path, v.encoded(current))
                v.atomic_write(exclude, original_exclude + added_ignore)
                if shared is None: v.atomic_write(shared_path, v.encoded({'ignore': added_ignore.decode()}))
                v.atomic_write(receipt_path, v.encoded({'group': group, 'original_missing': prior[path] is None}))
            else:
                groups.remove(receipt['group'])
                if not groups: del current['hooks']['SessionStart']
                if not current['hooks']: del current['hooks']
                if not current and receipt['original_missing']: path.unlink()
                else: v.atomic_write(path, v.encoded(current))
                if shared is None: raise v.Conflict('Missing shared recovery ignore receipt')
                others = [p for p in receipt_path.parent.glob('hooks-*.json') if p != receipt_path]
                if not others:
                    block = shared['ignore'].encode()
                    if block:
                        if (prior[exclude] or b'').count(block) != 1: raise v.Conflict('Hook ignore block was changed')
                        v.atomic_write(exclude, prior[exclude].replace(block, b'', 1))
                    shared_path.unlink()
                receipt_path.unlink()
        except Exception:
            for p, data in prior.items():
                if data is not None: v.atomic_write(p, data)
                elif p.exists(): p.unlink()
            raise
        return {'result': action + 'ed', 'path': str(path), 'trust': 'Review the exact hook in Codex Settings > Hooks before relying on automatic recovery'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    hp = sub.add_parser('hook')
    hp.add_argument('--project', help='Reviewed launcher target; requires --from-cwd')
    hp.add_argument('--from-cwd', help='Only accept hook events from this launcher directory')
    for name in ('save', 'read', 'delivery-check', 'resume-next', 'install', 'remove', 'status'):
        p = sub.add_parser(name); p.add_argument('--project', required=True)
        if name in ('save', 'read', 'delivery-check', 'resume-next'): p.add_argument('--session', required=True)
        if name == 'delivery-check':
            p.add_argument('--packet', required=True)
            p.add_argument('--task', required=True)
        if name == 'save':
            p.add_argument('--input', required=True); p.add_argument('--expected-version', type=int, required=True)
            p.add_argument('--replace-task', action='store_true')
            p.add_argument('--stop-when', help='Stop condition for a confirmed native Persistent build')
            p.add_argument('--failed-repair', help='Evidence of an unsuccessful repair of the same finding')
            p.add_argument('--progress', help='Evidence the finding was resolved')
    args = parser.parse_args()
    try:
        if args.command == 'hook': result = hook(json.loads(sys.stdin.read(64000)), args.project, args.from_cwd)
        elif args.command == 'delivery-check':
            result = delivery_check(args.project, args.session, args.task, args.packet)
        elif args.command == 'read': result = {'context': context(args.project, args.session)}
        elif args.command == 'resume-next': result = resume_next(args.project, args.session)
        elif args.command == 'save': result = save(args.project, args.session, v.load_json(Path(args.input)), args.expected_version, args.replace_task,
                                                   stop_when=args.stop_when, failed_repair=args.failed_repair, progress=args.progress)
        else: result = configure(args.project, args.command)
        print(json.dumps(result)); return 0
    except (v.Conflict, OSError, ValueError, KeyError, TypeError) as exc:
        if args.command == 'hook':
            print(json.dumps({'continue': False, 'stopReason': 'Vibestack recovery needs reconciliation: ' + str(exc)}))
        else: print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1 if args.command != 'hook' else 0


if __name__ == '__main__':
    raise SystemExit(main())

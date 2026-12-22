#!/usr/bin/env python3
"""Durable commitments and packet checks; never dispatches or publishes."""
import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys
import vibestack as v
import routing
import task_store
import verification
import workflow_health as health
from scratch_store import UnsafeStoreError

TASK_STATES = ('open', 'blocked', 'done', 'cancelled')
DOC_STATES = ('needed', 'drafting', 'review', 'accepted', 'queued', 'published', 'blocked', 'not_needed')
DOC_NEXT = {'needed': {'drafting','blocked','not_needed'}, 'drafting': {'review','blocked'},
            'review': {'drafting','accepted','blocked'}, 'accepted': {'queued','blocked'},
            'queued': {'published','blocked'}, 'blocked': {'needed','drafting','review','accepted','queued'},
            'published': set(), 'not_needed': set()}


def text(value, maximum=2000):
    if not isinstance(value,str) or not value.strip() or len(value)>maximum: raise v.Conflict('Missing or oversized text')
    return value


def record_outcome(task, check, evidence):
    if not isinstance(check, dict) or not evidence:
        raise v.Conflict('Provide an outcome check and a reference to the observation')
    surface = text(check.get('surface'))
    observed = text(check.get('observed'))
    basis, coverage, verdict = (check.get(k) for k in ('basis', 'coverage', 'verdict'))
    if basis not in ('direct', 'supporting') or coverage not in ('full', 'partial', 'unknown') or verdict not in ('yes', 'no', 'partial', 'unknown'):
        raise v.Conflict('Invalid outcome basis, coverage or verdict')
    target = task.get('outcome_surface', task['objective'])
    if verdict in ('yes', 'no') and (basis != 'direct' or surface != target):
        raise v.Conflict('A conclusive answer requires direct evidence from the requested surface')
    if verdict == 'yes' and coverage != 'full':
        raise v.Conflict('An affirmative answer requires full requested coverage')
    if verdict == 'no' and coverage != 'full':
        text(check.get('counterexample'))
    row = {'surface': surface, 'observed': observed, 'basis': basis, 'coverage': coverage,
           'verdict': verdict, 'evidence': evidence, 'at': datetime.now(timezone.utc).isoformat()}
    if verdict == 'no' and coverage != 'full':
        row['counterexample'] = check['counterexample']
    task['outcome_check'] = verification.compare(task, check, row)


def require_outcome(task, claim):
    check = task.get('outcome_check') or {}
    verdict = check.get('verdict')
    if task['state'] == 'blocked':
        raise v.Conflict('Reconcile the current blocker and reopen before claiming success')
    if verdict in ('yes', 'no') and (verification.gaps(task, check) or not check.get('evidence')):
        raise v.Conflict('Recheck the requested result with a direct Main readback')
    if task['state'] == 'cancelled' or (verdict != 'yes' and not (
            claim == 'done' and task.get('request_kind') == 'assess' and verdict == 'no')):
        raise v.Conflict('The requested outcome has no supporting direct verdict for this claim')
    route = task.get('routing') or {}
    if routing.pending(task) or (route.get('route') == 'subagent' and not routing.reviewed(task)):
        raise v.Conflict('Complete independent review of each native job first')
    packet = task.get('packet')
    if route.get('route') == 'executor' and route.get('benefit') and (
            not packet or route.get('packet_id') != packet.get('packet_id')):
        raise v.Conflict('The current handoff needs its own reviewed assignment')
    if (packet and packet['state'] != 'reviewed') or ((task.get('routing') or {}).get('route') == 'executor' and not packet):
        raise v.Conflict('Independently review the current assignment first')
    if task.get('business_outcome') or task.get('acceptance'):
        check_acceptance(task)


def pending_packet(task):
    return bool(task.get('packet') and task['packet']['state'] != 'reviewed')


def record_blocker(task, task_id, check, evidence):
    if not isinstance(check, dict) or check.get('task_id') != task_id or not evidence:
        raise v.Conflict('Verify the blocker for this assignment and reference the observation')
    basis = check.get('basis')
    if basis not in ('direct', 'explicit_hold', 'required_approval'):
        raise v.Conflict('Inspect the required surface or cite the actual hold or approval rule')
    target = text(check.get('required_surface'))
    if target != text(check.get('checked_surface')) or (basis == 'direct' and task.get('blocker_surface') and target != task['blocker_surface']):
        raise v.Conflict('The observed blocker must match the required surface')
    task['blocker_check'] = {'task_id': task_id, 'basis': basis, 'required_surface': target,
                             'requirement': text(check.get('requirement')), 'observed': text(check.get('observed')),
                             'next_action': text(check.get('next_action')), 'evidence': evidence,
                             'at': datetime.now(timezone.utc).isoformat()}


def week_period(value):
    if not isinstance(value,dict) or set(value)!={'start','end'}: raise v.Conflict('Week must have start and end dates')
    try:
        if not all(isinstance(value[k],str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',value[k]) for k in ('start','end')): raise ValueError()
        start=date.fromisoformat(value['start']);end=date.fromisoformat(value['end'])
        if end != start+timedelta(days=6): raise ValueError()
    except (ValueError,OverflowError): raise v.Conflict('Week must contain seven consecutive calendar days')
    return value


def canary_rows(rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=12: raise v.Conflict('Provide one to twelve source canaries')
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'expected_source','stored_parent','current_parent','disposition','side_effects'}:
            raise v.Conflict('Invalid source canary fields')
        for key in ('expected_source','stored_parent','current_parent'):
            if not isinstance(row[key],str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}',row[key]):
                raise v.Conflict('Source canaries require normalized non-sensitive aliases')
        if row['disposition'] not in ('allow','hold') or type(row['side_effects']) is not bool:
            raise v.Conflict('Invalid source canary outcome')
    return rows


def mismatch(row):
    return row['expected_source'] != row['stored_parent'] or row['expected_source'] != row['current_parent']


def location(project, session):
    root, common, _ = v.identify(project)
    v.validate_parent_paths(root,common)
    info = v.status(project,session)
    if not info['installed'] or info['role'] != 'main': raise v.Conflict('Only the registered Main manages its commitments')
    return root, common, common/'vibestack/commitments'/(v.checked_id(session,'Main')+'.json'), info


def read(project, session, *, active=False, include=None):
    _, _, path, info = location(project, session)
    if active and not include:
        include = info['session'].get('checkpoint', {}).get('task_id')
    return task_store.load(path, active=active, include=include)


def task_binding(info):
    return {'build_id': info['session'].get('build_id'), 'worktree': info['worktree'],
            'scope_digest': v.file_hash(v.encoded(info['session'].get('scope')))}


def dispatch_for_task(common, info, task):
    pair = info['pair']
    preference = v.dispatch_preference(common, pair)
    grant = task.get('dispatch_once', {})
    if (pair and grant.get('pair') == pair and grant.get('preference') == preference
            and grant.get('binding') == task_binding(info)):
        return 'use_task_permission'
    return v.routine_handoff(pair, preference)


def dispatch_decision(common, info, tasks, task_id, packet_id=None):
    """One decision for preflight, assignment under lock, and the last check before sending."""
    from recovery import continuation
    if task_id not in tasks:
        raise v.Conflict('Unknown commitment')
    task = tasks[task_id]
    state = info['session']
    if state['mode'] != 'build' or not state.get('scope') or task['state'] != 'open':
        return {'next': 'resolve_scope_or_state'}
    step = continuation(info, tasks)
    if step.get('task_id') != task_id or step['action'] in ('reconcile_current', 'stop_repair_limit'):
        return {'next': 'reconcile_current', 'recovery': step['action']}
    packet = task.get('packet')
    for owner, other in tasks.items():
        if routing.pending(other):
            return {'next': 'reconcile_subagents', 'task_id': owner, 'jobs': routing.pending(other)}
        if pending_packet(other):
            if (owner == task_id and packet_id is not None and packet['packet_id'] == packet_id
                    and packet['state'] == 'pending' and packet.get('binding') == task_binding(info)
                    and packet.get('pair') == info['pair'] and packet.get('executor') == info['executor']
                    and step['action'] == 'reconcile_delivery'):
                continue
            return {'next': 'reconcile_packet', 'task_id': owner, 'packet_id': other['packet']['packet_id']}
    if packet_id is not None:
        if (not packet or packet['state'] != 'pending' or packet_id != packet['packet_id']
                or state['checkpoint']['phase'] not in ('in_progress', 'waiting_executor')):
            return {'next': 'reconcile_current'}
        root, target_common, revision = v.identify(packet['worktree'])
        if target_common != common or str(root) != packet['worktree'] or revision != packet['base_revision']:
            return {'next': 'reconcile_current'}
    elif step['action'] not in ('continue', 'verify_requested_outcome') or state['checkpoint']['phase'] != 'in_progress':
        return {'next': 'reconcile_current'}
    route = (task.get('routing') or {}).get('route')
    if route in ('main', 'subagent'):
        return {'next': 'respect_current_owner', 'route': route}
    if not info['pair'].get('executor_thread') or info['executor']['state'] != 'selected':
        return {'next': 'resolve_executor_setup'}
    if route in ('specialist', 'user_directed', 'main_decision', 'main_tiny'):
        return {'next': 'respect_current_owner', 'route': route}
    return {'next': dispatch_for_task(common, info, task)}


def dispatch_check(project, session, task_id, packet_id=None):
    _, common, _ = v.identify(project)
    with v.locked(common):
        _, _, path, info = location(project, session)
        ledger = task_store.load(path, active=True, include=task_id)
        decision = dispatch_decision(common, info, ledger['tasks'], task_id, packet_id)
        if decision['next'] in ('use_standing', 'use_task_permission'):
            health.require(info, path, ledger, task_id)
        return decision


def candidate(project):
    root,_,head=v.identify(project)
    h=hashlib.sha256()
    names=subprocess.check_output(['git','-C',str(root),'ls-files','--cached','--others','--exclude-standard','-z']).split(b'\0')
    for name in sorted(set(n for n in names if n)):
        path=root/name.decode()
        # Hash tracked and nonignored files without following symlinks outside the copy.
        data=('symlink:'+str(path.readlink())).encode() if path.is_symlink() else path.read_bytes() if path.is_file() else b'<deleted>'
        h.update(len(name).to_bytes(8,'big')+name+len(data).to_bytes(8,'big')+data)
    return {'worktree':str(root),'revision':head,'files_sha256':h.hexdigest()}


def mutate(project,session,expected,operation):
    root,common,path,info=location(project,session)
    with v.locked(common):
        info = v.status(project, session)
        if not info['installed'] or info['role'] != 'main':
            raise v.Conflict('Reconcile the Main installation before changing commitments')
        if not isinstance(operation,dict): raise v.Conflict('Operation must be an object')
        task_id=v.checked_id(operation.get('task_id'),'task ID')
        with health.guard_registration(info, path, operation, loading=True):
            ledger=task_store.load(path, active=operation.get('action') != 'worker_bound', include=task_id)
        if type(expected) is not int or ledger['version']!=expected: raise v.Conflict('Commitments changed; read and reconcile first')
        kind=operation.get('action')
        tasks=ledger['tasks'];task=tasks.get(task_id)
        if kind in ('route','assign','worker_launch'):
            stopped = info['session']['mode'] == 'off' and 'session_id' in info['session']
            if stopped or info['session'].get('checkpoint', {}).get('phase') == 'suspended':
                raise v.Conflict('reconcile_current — check the suspended task and current authority first')
            if info['session']['mode'] == 'build':
                if operation.get('access', 'read') not in ('read','edit'):
                    raise v.Conflict('Specify read or edit access')
                edit = operation.get('access') == 'edit'
                if info['lanes'] and kind == 'route' and operation.get('route') in ('main','main_tiny'):
                    edit = operation.get('access', 'edit') == 'edit'
                health.require(info, path, ledger, task_id, write=kind != 'assign' and edit)
        prior_closed_confirmation=bool(task and task['state'] in ('done','cancelled') and task.get('scratch_confirmation'))
        evidence=operation.get('evidence',[])
        if not isinstance(evidence,list) or len(evidence)>12: raise v.Conflict('Invalid evidence')
        for item in evidence:text(item,1000)
        if kind=='add':
            if task is not None: raise v.Conflict('Commitment already exists')
            if type(operation.get('business_outcome',False)) is not bool: raise v.Conflict('business_outcome must be a boolean')
            objective = text(operation.get('objective'))
            request_kind = operation.get('request_kind', 'deliver')
            if request_kind not in ('deliver', 'assess'): raise v.Conflict('Choose deliver or assess')
            tasks[task_id]={'objective':objective, 'started_at':datetime.now(timezone.utc).timestamp(), 'authority':text(operation.get('authority')),
                            'outcome_surface':text(operation.get('outcome_surface', objective)), 'request_kind':request_kind,
                            'state':'open','evidence':evidence,'routing':None,'packet':None,'documents':{},'history':[],
                            'business_outcome':operation.get('business_outcome',False)}
            if 'requirements' in operation:
                tasks[task_id]['requirements'] = verification.validate_facts(operation['requirements'], expected=True)
            if 'blocker_surface' in operation:
                tasks[task_id]['blocker_surface'] = text(operation['blocker_surface'])
        elif task is None: raise v.Conflict('Unknown commitment')
        elif kind == 'requirements':
            if task['state'] not in ('open','blocked') or not evidence:
                raise v.Conflict('Reference the original request on an unfinished task')
            facts = verification.validate_facts(operation.get('requirements'), expected=True)
            if any(facts.get(k) != value for k, value in task.get('requirements', {}).items()):
                raise v.Conflict('Do not weaken or replace existing requirements')
            task['requirements'] = facts
            task.pop('outcome_check', None)
        elif kind == 'define_outcome':
            if 'outcome_surface' in task or task.get('outcome_check') or task['state'] not in ('open', 'blocked'):
                raise v.Conflict('Only an unverified open legacy task can define its outcome')
            if operation.get('request_kind') not in ('deliver', 'assess') or not evidence:
                raise v.Conflict('Reference the original request and its kind')
            task['outcome_surface'] = text(operation.get('outcome_surface'))
            task['request_kind'] = operation['request_kind']
        elif kind == 'outcome':
            if task['state'] == 'cancelled': raise v.Conflict('Cancelled commitment')
            record_outcome(task, operation.get('outcome_check'), evidence)
        elif kind=='state':
            state=operation.get('state')
            if state not in TASK_STATES or not evidence: raise v.Conflict('State needs valid status and evidence')
            if state == 'blocked':
                record_blocker(task, task_id, operation.get('blocker_check'), evidence)
            else:
                task.pop('blocker_check', None)
            if state in ('done','cancelled'):
                import scratch
                retention = scratch.retention(common, session, task_id)
                if retention not in ('absent','kept') and not task.get('scratch_confirmation'):
                    if operation.get('outputs_durable') is not True:
                        raise v.Conflict('Choose keep or verify outputs_durable in the closeout')
                    if pending_packet(task) or routing.pending(task) or any(d['state'] not in ('published','not_needed') for d in task['documents'].values()):
                        raise v.Conflict('Outstanding worker or documentation still depends on this task')
                    scratch.assert_idle(common, session, task_id)
                    task['scratch_confirmation'] = {'outputs_durable': True, 'no_dependent_worker': True,
                                                    'no_pending_publication': True, 'evidence': evidence}
            if state=='done' and (not task['routing'] or not task['documents']): raise v.Conflict('Record routing and documentation impact before completion')
            if state == 'done' and task['routing']['route'] == 'executor' and not task.get('packet'):
                raise v.Conflict('Executor route has no reviewed assignment. Dispatch it or record the actual change of owner first.')
            if state == 'done' and 'executor_batch' in task['routing'] and task['routing'].get('packet_id') != task['packet']['packet_id']:
                raise v.Conflict('The current split needs its own reviewed assignment')
            if state=='done' and task.get('packet') and task['packet']['state']!='reviewed': raise v.Conflict('Reconcile and review outstanding packet first')
            if state == 'done' and task['routing']['route'] == 'specialist':
                task['owner_receipt'] = text(operation.get('owner_receipt'), 1000)
            if state=='done' and any(d['state'] not in ('published','not_needed') for d in task['documents'].values()):
                raise v.Conflict('Documentation remains outstanding; report implementation complete separately')
            if state=='done' and task.get('issue', {}).get('state') == 'open':
                raise v.Conflict('Linked issue remains open; verify acceptance and record resolution first')
            if state=='done' and (task.get('business_outcome') or task.get('acceptance')): check_acceptance(task)
            if state == 'done':
                if 'outcome_check' in operation:
                    record_outcome(task, operation['outcome_check'], evidence)
                require_outcome(task, 'done')
            elif state != task['state']:
                task.pop('outcome_check', None)
            task.update(state=state,evidence=evidence)
        elif kind=='scratch_confirm':
            if not evidence:
                raise v.Conflict('Scratch confirmation requires evidence')
            if any(operation.get(key) is not True for key in ('outputs_durable','no_dependent_worker','no_pending_publication')):
                raise v.Conflict('Confirm durable outputs, no dependent worker and no pending publication')
            if pending_packet(task) or routing.pending(task):
                raise v.Conflict('Reconcile outstanding packet before scratch confirmation')
            if any(d['state'] not in ('published','not_needed') for d in task['documents'].values()):
                raise v.Conflict('Documentation remains outstanding')
            task['scratch_confirmation']={'outputs_durable':True,'no_dependent_worker':True,
                                          'no_pending_publication':True,'evidence':evidence}
        elif kind=='issue':
            import re
            url = operation.get('url')
            state = operation.get('state')
            if not isinstance(url, str) or not re.fullmatch(r'https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/[1-9][0-9]*', url):
                raise v.Conflict('Use the actual GitHub issue URL')
            if state not in ('open', 'resolved') or not evidence:
                raise v.Conflict('Issue state requires evidence')
            if task.get('issue') and task['issue']['url'] != url:
                raise v.Conflict('Do not replace a linked issue silently')
            task['issue'] = {'url': url, 'state': state, 'evidence': evidence,
                             'resolution': text(operation.get('resolution')) if state == 'resolved' else None}
        elif kind == 'dispatch_once':
            pair = v.pair_for(common, session)
            if task['state'] != 'open' or not pair or pair['main_thread'] != session or not pair.get('executor_thread') or not evidence:
                raise v.Conflict('Task permission needs an open task, its registered pair and the user instruction')
            task['dispatch_once'] = {'pair': pair, 'preference': v.dispatch_preference(common, pair),
                                     'binding': task_binding(info), 'source': evidence}
        elif kind in ('worker_launch', 'worker_bound', 'worker_review', 'worker_stopped'):
            routing.change(operation, task, tasks, info, task_binding(info), evidence, candidate)
        elif kind=='route':
            route=operation.get('route');reason=text(operation.get('reason'))
            if route not in ('main','subagent','executor','main_tiny','main_decision','main_unavailable','specialist','user_directed'): raise v.Conflict('Invalid execution route')
            if route == 'main_tiny' and (type(operation.get('targets')) is not int or operation['targets'] != 1):
                raise v.Conflict('A tiny task has one target. Record targets=1 or route the batch to its owner.')
            if route in ('specialist', 'user_directed') and not evidence:
                raise v.Conflict('Identify the designated owner and the instruction establishing ownership in evidence')
            if pending_packet(task) or routing.pending(task):
                raise v.Conflict('Reconcile the existing executor assignment or native job before changing owners')
            if task['state'] not in ('open', 'blocked'):
                raise v.Conflict('Closed commitments cannot change owners')
            task['routing']={'route':route,'reason':reason,'at':datetime.now(timezone.utc).isoformat()}
            task.pop('outcome_check', None)
            if route == 'subagent':
                if info['session']['mode'] != 'build' or task['state'] != 'open':
                    raise v.Conflict('A native route needs an open build')
                routing.prepare(task, operation, info, task_binding(info))
            if route == 'executor':
                if operation.get('benefit') not in routing.PAIRED or not evidence:
                    raise v.Conflict('Identify reusable state, a restart need or an explicit pair request with evidence')
                task['routing']['benefit'] = operation['benefit']
            split = operation.get('executor_batch')
            if split is not None or 'main_keeps' in operation:
                if route != 'executor':
                    raise v.Conflict('Route a separable batch to the executor, or record the actual exception')
                task['routing'].update(executor_batch=text(split), main_keeps=text(operation.get('main_keeps')))
            if route == 'main_decision':
                if not operation.get('why_no_batch'):
                    raise v.Conflict('Identify why there is no independent implementation, testing, comparison or drafting batch')
                task['routing']['why_no_batch'] = text(operation['why_no_batch'])
            if route == 'main_unavailable':
                barrier = operation.get('barrier')
                if barrier not in ('busy', 'access', 'setup', 'authority') or not evidence:
                    raise v.Conflict('Identify the current availability barrier and its evidence')
                if barrier == 'authority' and dispatch_for_task(common, info, task) in ('use_standing', 'use_task_permission'):
                    raise v.Conflict('Routine handoff already authorized; record a newer restriction as user_directed')
                task['routing']['barrier'] = barrier
            if route == 'main_tiny':
                task['routing']['targets'] = 1
            if evidence:
                task['routing']['evidence'] = evidence
        elif kind=='assign':
            if task['state'] not in ('open','blocked'): raise v.Conflict('Closed task cannot dispatch')
            if info['session']['mode']!='build': raise v.Conflict('Assignment requires authorized build mode')
            if not task['routing'] or task['routing']['route']!='executor': raise v.Conflict('Record executor routing first')
            if not info['pair']['executor_thread'] or info['executor']['state']!='selected': raise v.Conflict('Resolve executor and model first')
            if task['packet'] and task['packet']['state']!='reviewed': raise v.Conflict('Reconcile outstanding packet before replacement')
            if task['routing'].get('benefit') not in routing.PAIRED:
                raise v.Conflict('Reassess a legacy route before sending a new packet')
            if any(other is not task and other['packet'] and other['packet']['state']!='reviewed' for other in tasks.values()): raise v.Conflict('Existing executor assignment must be reconciled first')
            decision = dispatch_decision(common, info, tasks, task_id)
            if decision['next'] not in ('use_standing', 'use_task_permission'):
                raise v.Conflict('Assignment withheld: ' + decision['next'])
            target=operation.get('worktree');target_root,target_common,_=v.identify(text(target))
            if target_common!=common: raise v.Conflict('Packet worktree must belong to this project')
            access = operation.get('access', 'edit')
            if access not in ('read','edit'):
                raise v.Conflict('Specify read or edit access')
            health.worker(info, target, task_id, write=access == 'edit')
            task.pop('outcome_check', None)
            task['packet']={'access':access,'packet_id':v.checked_id(operation.get('packet_id'),'packet ID'),'thread_id':info['pair']['executor_thread'],
                            'worktree':str(target_root),'base_revision':v.git(target_root,'rev-parse','HEAD'),
                            'state':'pending','candidate':None,
                            'binding':task_binding(info), 'pair':info['pair'], 'executor':info['executor']}
            task['routing']['packet_id'] = task['packet']['packet_id']
            task['packet']['prepared_at'] = datetime.now(timezone.utc).isoformat()
        elif kind=='packet_state':
            packet=task['packet'];state=operation.get('state')
            if not packet or packet['packet_id']!=operation.get('packet_id'): raise v.Conflict('Wrong packet')
            if state not in ('sent','uncertain','running') or packet['state'] not in ('pending','sent','uncertain','running','returned') or (packet['state']=='returned' and state=='uncertain'): raise v.Conflict('Invalid dispatch state')
            if state in ('sent','running') and not evidence: raise v.Conflict('Record native delivery evidence before marking the packet sent or running')
            if packet['state']!='returned': packet['state']=state
            if state in ('sent','running'): packet['delivery_evidence']=evidence
        elif kind == 'settle_cancelled_packet':
            packet = task.get('packet')
            if task['state'] != 'cancelled' or not pending_packet(task) or not evidence:
                raise v.Conflict('A cancelled assignment needs a verified worker stop or non-delivery receipt')
            if any(operation.get(k) != packet[k] for k in ('packet_id', 'thread_id', 'worktree')):
                raise v.Conflict('Cancellation receipt belongs to a different assignment')
            disposition = operation.get('disposition')
            if disposition not in ('stopped','never_sent') or (disposition == 'never_sent' and packet.get('delivery_evidence')):
                raise v.Conflict('Reconcile actual delivery and worker status')
            task['cancelled_packet'] = {**packet, 'disposition': disposition, 'evidence': evidence,
                                        'review': text(operation.get('review'))}
            task['packet'] = None
        elif kind=='acceptance':
            mode=operation.get('mode')
            if mode not in ('scheduled','non_scheduled'): raise v.Conflict('Choose scheduled or non_scheduled acceptance')
            category=operation.get('category','general')
            if category not in ('general','weekly_gl','deals_recovery') or (category=='weekly_gl' and mode!='scheduled'):
                raise v.Conflict('Invalid acceptance category')
            prior=task.get('acceptance')
            if prior and (mode!=prior.get('mode') or category!=prior.get('category','general')):
                raise v.Conflict('Acceptance mode and category cannot change within a commitment; record a newly authorized scope separately')
            fields=list(('transport','content','first_cycle') if mode=='scheduled' else ('transport','content','outcome'))
            if category=='deals_recovery': fields.append('source_history')
            checks=operation.get('checks')
            if not isinstance(checks,dict) or set(checks)!=set(fields): raise v.Conflict('Acceptance requires each applicable evidence reference')
            for key,row in checks.items():
                statuses=('pending','failed','verified','not_applicable') if key=='transport' and mode=='non_scheduled' and category=='general' else ('pending','failed','verified')
                if not isinstance(row,dict) or set(row)!={'status','evidence'} or row['status'] not in statuses:
                    raise v.Conflict('Each acceptance check needs status and evidence')
                text(row['evidence'],1000)
            if prior and ((prior['checks']['transport']['status']=='not_applicable') != (checks['transport']['status']=='not_applicable')):
                raise v.Conflict('Transport applicability cannot change within a commitment')
            acceptance={'mode':mode,'category':category,'checks':checks}
            if category=='deals_recovery' and 'source_canaries' in operation:
                acceptance['source_canaries']=canary_rows(operation['source_canaries'])
            if category=='deals_recovery' and 'remediation_evidence' in operation:
                acceptance['remediation_evidence']=text(operation['remediation_evidence'],1000)
            if category=='weekly_gl':
                for key in ('intended_week','workbook_week'):
                    value=operation.get(key)
                    acceptance[key]=week_period(value) if value is not None else None
                if prior and prior.get('intended_week') is not None and acceptance['intended_week']!=prior['intended_week']:
                    raise v.Conflict('Intended week cannot change within a commitment')
                if checks['content']['status']=='verified' and (acceptance['intended_week'] is None or acceptance['workbook_week'] is None):
                    raise v.Conflict('Verified weekly content requires both actual week periods')
            task.setdefault('acceptance_history',[]).append(acceptance)
            task['acceptance']=acceptance
            task.pop('outcome_check', None)
        elif kind=='review':
            packet=task['packet']
            if not packet or packet['state']!='returned' or not evidence: raise v.Conflict('Verify return and provide independent review evidence first')
            if not packet.get('delivery_evidence'): raise v.Conflict('Record native delivery evidence before independent review')
            if packet['candidate']!=candidate(packet['worktree']): raise v.Conflict('Candidate changed after return; verify again')
            task.pop('outcome_check', None)
            packet['state']='reviewed';task['evidence']=evidence
        elif kind=='document':
            key=v.checked_id(operation.get('document_id'),'documentation obligation')
            state=operation.get('state');prior=task['documents'].get(key)
            if state not in DOC_STATES or (prior and state!=prior['state'] and state not in DOC_NEXT[prior['state']]): raise v.Conflict('Invalid documentation transition')
            if not prior and state not in ('needed','not_needed'): raise v.Conflict('Start documentation as needed or not_needed')
            if not evidence: raise v.Conflict('Documentation needs evidence or no-impact rationale')
            row={**(prior or {}),'state':state,'evidence':evidence,'next_action':text(operation.get('next_action'))}
            for name in ('request_id','source_revision','publication_job','readback_receipt'):
                if name in operation:row[name]=text(operation[name],1000)
            if state in ('accepted','queued','published') and not row.get('source_revision'): raise v.Conflict('Accepted source revision required')
            if state=='queued' and not row.get('publication_job'): raise v.Conflict('Publication job required')
            if state=='published' and not row.get('readback_receipt'): raise v.Conflict('Verified reader receipt required')
            task['documents'][key]=row
        else: raise v.Conflict('Unknown operation')
        if task is not None:
            # Under the shared ledger lock, invalidate stale eligibility before committing
            # any new task activity. Missing legacy allocations are never created.
            import scratch
            if kind == 'scratch_confirm':
                # Confirmation requires no live writer. Preserve a confirmed
                # completed task's original cleanup deadline on repetition.
                scratch.assert_idle(common, session, task_id)
                if not prior_closed_confirmation:
                    scratch.disarm(common, session, task_id)
            elif not (kind == 'state' and operation.get('state') in ('done','cancelled')):
                scratch.disarm(common, session, task_id)
                task.pop('scratch_confirmation', None)
            if kind not in ('state', 'scratch_confirm'):
                task.pop('blocker_check', None)
            event = {'action':kind,'at':datetime.now(timezone.utc).isoformat(),'evidence':evidence}
            if kind in ('worker_launch', 'worker_bound', 'worker_review', 'worker_stopped'):
                event['job'] = operation['job']
                if kind == 'worker_bound':
                    event.update(agent_id=operation['agent_id'], observed=operation.get('observed'))
                if kind == 'worker_review':
                    event.update(review=operation['review'], receipt=operation['receipt'])
            if kind == 'route':
                event.update({k: value for k, value in task['routing'].items() if k not in ('at', 'evidence')})
            task['history'].append(event)
        ledger['version']+=1
        directory = None
        if (kind in ('route', 'assign') and info['session']['mode'] == 'build'
                and task['state'] == 'open' and task['routing']['route'] != 'main_tiny'):
            directory = scratch.prepare(common, session, task_id)
        with health.guard_registration(info, path, operation):
            if kind == 'add' and info['session']['mode'] == 'build':
                health.release(info)
            task_store.commit(path, ledger, task_id)
        if directory is not None:
            return {**ledger, 'scratch_path': str(directory)}
        if task is not None and task['state'] in ('done','cancelled') and task.get('scratch_confirmation'):
            try:
                result = scratch.arm(common, session, task_id)
                if result is not None:
                    return {**ledger, 'scratch_cleanup': result}
            except (OSError, ValueError, scratch.UnsafeStoreError) as exc:
                # The ledger is already durable. Do not misreport a successful CAS as
                # rejected; cleanup remains unarmed and can be confirmed again.
                return {**ledger, 'scratch_cleanup': {'state':'not_scheduled','reason':str(exc)}}
        return ledger


def verify_return(project,session,task_id,expected,result):
    if not isinstance(result,dict):raise v.Conflict('Return must be an object')
    _,common,path,_=location(project,session)
    with v.locked(common):
        ledger=task_store.load(path, active=True, include=task_id)
        if ledger['version']!=expected:raise v.Conflict('Commitments changed')
        task=ledger['tasks'].get(task_id);packet=task.get('packet') if task else None
        if not packet or packet['state']=='reviewed':raise v.Conflict('No pending return')
        if packet['state'] not in ('sent','running','returned') or not packet.get('delivery_evidence'):
            raise v.Conflict('Record native delivery evidence before verifying a return')
        for key,value in [('task_id',task_id),('packet_id',packet['packet_id']),('thread_id',packet['thread_id']),('worktree',packet['worktree'])]:
            if result.get(key)!=value:raise v.Conflict('Stale or unrelated executor return: '+key)
        observed=candidate(packet['worktree'])
        if result.get('candidate')!=observed:raise v.Conflict('Return does not match current candidate')
        task.pop('outcome_check', None)
        task.pop('blocker_check', None)
        packet.update(state='returned',candidate=observed)
        ledger['version']+=1;task_store.commit(path, ledger, task_id)
        return {'result':'identity_verified','independent_review_required':True,'version':ledger['version']}


def summary(project,session):
    return pending_summary(read(project,session,active=True))


def pending_summary(ledger):
    pending=[{'task_id':key,'objective':row['objective'],'state':row['state'],
              'packet':row['packet'],'native_jobs':routing.pending(row),'documentation':row['documents']} for key,row in ledger['tasks'].items()
             if task_store.outstanding(row)]
    return {'version':ledger['version'],'pending_count':len(pending),'pending':pending[:8],
            'note':'Outstanding commitments are not new authority. Read the ledger for any remaining entries.'}


def check_acceptance(task):
    acceptance=task.get('acceptance')
    if not acceptance: raise v.Conflict('Business acceptance evidence is required before widening')
    fields=list(('transport','content','first_cycle') if acceptance.get('mode')=='scheduled' else ('transport','content','outcome') if acceptance.get('mode')=='non_scheduled' else ())
    if acceptance.get('category')=='deals_recovery': fields.append('source_history')
    if not fields or not isinstance(acceptance.get('checks'),dict) or set(acceptance['checks'])!=set(fields):
        raise v.Conflict('Business acceptance is incomplete')
    for field in fields:
        check=acceptance['checks'][field]
        allowed=('verified','not_applicable') if field=='transport' and acceptance.get('mode')=='non_scheduled' and acceptance.get('category')=='general' else ('verified',)
        if not isinstance(check,dict) or check.get('status') not in allowed: raise v.Conflict('Business acceptance has pending or failed checks')
        text(check.get('evidence'),1000)
    if acceptance.get('category')=='weekly_gl':
        intended=week_period(acceptance.get('intended_week')); workbook=week_period(acceptance.get('workbook_week'))
        if intended!=workbook: raise v.Conflict('Workbook week does not match the intended week')
    if acceptance.get('category')=='deals_recovery':
        rows=canary_rows(acceptance.get('source_canaries'))
        if any(mismatch(row) and (row['disposition']=='allow' or row['side_effects']) for row in rows):
            raise v.Conflict('A current acted or allowed source mismatch blocks widening and completion')
        if any(row['side_effects'] for row in rows): raise v.Conflict('Source canaries must be read-only')
        history=task.get('acceptance_history',[])
        prior_unsafe=any(mismatch(row) and (row['disposition']=='allow' or row['side_effects'])
                         for historic in history[:-1] if historic.get('source_canaries')
                         for row in canary_rows(historic['source_canaries']))
        if prior_unsafe and not acceptance.get('remediation_evidence'):
            raise v.Conflict('Prior source mismatch requires remediation evidence and fresh canaries')
        if prior_unsafe: text(acceptance['remediation_evidence'],1000)
        if not any(not mismatch(row) and row['disposition']=='allow' for row in rows):
            raise v.Conflict('A positive in-scope source canary is required')
        if not any(mismatch(row) and row['disposition']=='hold' for row in rows):
            raise v.Conflict('A historical source mismatch held without effects is required')
    return acceptance


def guard_widen(project,session,task_id):
    task=read(project,session)['tasks'].get(task_id)
    if not task: raise v.Conflict('Unknown commitment')
    acceptance=check_acceptance(task)
    if acceptance.get('mode') == 'scheduled':
        require_outcome(task, 'yes')
    return {'task_id':task_id,'eligible':True,'acceptance':acceptance,
            'note':'Review the referenced evidence and obtain any separate authority before widening; this guard does not grant it.'}


def issue_observation(url):
    match=re.fullmatch(r'https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/([1-9][0-9]*)',url)
    if not match: raise v.Conflict('Invalid linked issue URL')
    owner,repo,number=match.groups()
    try:
        output=subprocess.check_output(['gh','api',f'repos/{owner}/{repo}/issues/{number}'],stderr=subprocess.DEVNULL,timeout=15)
        value=json.loads(output)
        if value.get('html_url')!=url or value.get('state') not in ('open','closed') or 'pull_request' in value: raise ValueError('Unexpected issue response')
        return {'state':value['state'],'url':url,'observed_at':datetime.now(timezone.utc).isoformat()}
    except (OSError,subprocess.SubprocessError,ValueError,TypeError,KeyError):
        return {'state':'unknown','url':url,'reason':'GitHub issue could not be verified'}


def pre_report(project,session,task_id,claim=None):
    _, _, path, info = location(project,session)
    ledger=task_store.load(path); task=ledger['tasks'].get(task_id)
    if not task: raise v.Conflict('Unknown commitment')
    issue=task.get('issue'); observed=issue_observation(issue['url']) if issue else None
    mismatch=bool(issue and observed and observed['state']!='unknown' and
                  (issue['state']=='open') != (observed['state']=='open'))
    outstanding=[{'task_id':key,'objective':row['objective'],'state':row['state'],'packet':row['packet'],'native_jobs':routing.pending(row),
                  'documentation':{k:d for k,d in row['documents'].items() if d['state'] not in ('published','not_needed')}}
                 for key,row in ledger['tasks'].items() if row['state'] not in ('done','cancelled') or pending_packet(row) or routing.pending(row) or
                 any(d['state'] not in ('published','not_needed') for d in row['documents'].values())]
    related=[{'task_id':key,'objective':row['objective'],'state':row['state']} for key,row in ledger['tasks'].items()
             if key!=task_id and issue and row.get('issue',{}).get('url')==issue['url']]
    incomplete = any(d['state'] not in ('published','not_needed') for d in task['documents'].values())
    unresolved = bool(issue and (issue['state'] != 'resolved' or observed['state'] != 'closed'))
    check = task.get('outcome_check') or {}
    status = 'unverified'
    if task['state'] in ('blocked','cancelled'):
        status = task['state']
    elif incomplete or unresolved or check.get('verdict') == 'partial' or check.get('gaps'):
        status = 'partial'
    elif check.get('verdict') in ('yes','no'):
        try:
            require_outcome(task, 'done')
            status = 'verified' if check['verdict'] == 'yes' else 'negative'
        except v.Conflict:
            status = 'partial'
    checkpoint = info['session'].get('checkpoint', {})
    if checkpoint.get('task_id') == task_id and (checkpoint.get('phase') == 'suspended' or checkpoint.get('needs_reconciliation')):
        status = 'held'
        if claim:
            raise v.Conflict('Reconcile the user hold or changed scope before reporting')
    if claim == 'blocked':
        if task['state'] != 'blocked' or (task.get('blocker_check') or {}).get('task_id') != task_id:
            raise v.Conflict('Verify the current blocker on this task before asking the user to intervene')
    elif claim:
        require_outcome(task, claim)
        if incomplete or unresolved:
            raise v.Conflict('Resolve outstanding documentation and issue status before an unqualified claim')
        if claim == 'done':
            import scratch
            common = v.identify(project)[1]
            if scratch.retention(common, session, task_id) == 'undecided':
                raise v.Conflict('Managed scratch still needs keep or a confirmed seven-day deadline')
        if claim == 'done' and task['state'] != 'done':
            raise v.Conflict('Close and reconcile this commitment before reporting done')
    outside = []
    if claim == 'done' and task.get('started_at'):
        import scratch
        root, common, _ = v.identify(project)
        if scratch.configured_store(common, session):
            outside = scratch.outside_candidates(root, task_id, task['started_at'])
    if claim and (task_store.index(path)['version'] != ledger['version']
                  or v.session_state(path.parents[2],session) != info['session']):
        raise v.Conflict('Commitment or scope changed during verification. Recheck the current result')
    return {'version':ledger['version'],'task_id':task_id,'recorded_issue':issue,'observed_issue':observed,'issue_mismatch':mismatch,
            'outside_review_only': outside,
            'report_status':status, 'requirements':task.get('requirements', {}),
            'requested_outcome':task['objective'], 'requested_surface':task.get('outcome_surface', task['objective']),
            'outcome_check':task.get('outcome_check'), 'blocker_check':task.get('blocker_check'),
            'outstanding':outstanding,'same_issue_commitments':related,
            'note':'Reconcile actual issue status, documentation and any overlapping commitments before reporting. Unknown is not closed. This read does not change the ledger.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('health','read','summary','update','verify-return','candidate','guard-widen','pre-report','dispatch-check'))
    p.add_argument('--project',required=True);p.add_argument('--session');p.add_argument('--input');p.add_argument('--expected-version',type=int);p.add_argument('--task')
    p.add_argument('--release', help='Expected installed package digest for the health check')
    p.add_argument('--probe', action='store_true', help='Test a disposable write in coordination storage')
    p.add_argument('--write', action='store_true', help='Check edit access and applicable lane ownership')
    p.add_argument('--packet', help='Recheck only this just-prepared packet immediately before first send')
    p.add_argument('--claim', choices=('yes', 'done', 'blocked'), help='Verify the claim for this task')
    a=p.parse_args()
    try:
        if a.action=='health':
            out = health.health(a.project,a.session,a.task,expected=a.release,probe=a.probe,write=a.write)
            print(json.dumps(out))
            return 0 if out['status']=='ready' else 1
        if a.action=='candidate':out=candidate(a.project)
        elif a.action=='read':
            out=read(a.project,a.session,active=bool(a.task),include=a.task)
            if a.task:
                out['tasks'] = {a.task: out['tasks'][a.task]}
        elif a.action=='summary':out=summary(a.project,a.session)
        elif a.action=='guard-widen':out=guard_widen(a.project,a.session,a.task)
        elif a.action=='dispatch-check':out=dispatch_check(a.project,a.session,a.task,a.packet)
        elif a.action=='pre-report':out=pre_report(a.project,a.session,a.task,a.claim)
        elif a.action=='verify-return':out=verify_return(a.project,a.session,a.task,a.expected_version,v.load_json(Path(a.input)))
        else:
            operation = v.load_json(Path(a.input))
            out=mutate(a.project,a.session,a.expected_version,operation)
            key = operation['task_id']
            out['tasks'] = {key: out['tasks'][key]}
        print(json.dumps(out));return 0
    except (v.Conflict,OSError,ValueError,TypeError,KeyError,UnsafeStoreError) as exc:print(json.dumps({'error':str(exc)}),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())

"""Recommend an owner and track native work. Never starts a model or grants permission."""
import argparse
import json
from pathlib import Path
import sys
import vibestack as v

POLICY = Path(__file__).resolve().parents[1] / 'routing.json'
FRESH = ('batch', 'context', 'parallel')
PAIRED = ('shared_state', 'restart', 'explicit_pair')


def profiles(path=POLICY):
    data = v.load_json(path)
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('profiles'), list):
        raise v.Conflict('Invalid routing policy')
    result = {}
    active = set()
    for row in data['profiles']:
        if not isinstance(row, dict):
            raise v.Conflict('Invalid profile')
        key = v.checked_id(row.get('id'), 'profile')
        if key in result or row.get('status') not in ('active', 'candidate', 'retired'):
            raise v.Conflict('Duplicate profile or invalid status')
        if not isinstance(row.get('benchmark'), str) or not row['benchmark'].strip():
            raise v.Conflict('Reference the benchmark or trial plan')
        for role in ('main', 'worker'):
            v.validate_executor(row.get(role))
        if not isinstance(row.get('benefits'), list) or not row['benefits']:
            raise v.Conflict('List supported benefits')
        for benefit in row['benefits']:
            if benefit not in FRESH:
                raise v.Conflict('Unknown delegation benefit')
            match = (row['main']['model'], row['main']['thinking'], benefit)
            if row['status'] == 'active':
                if match in active:
                    raise v.Conflict('Ambiguous active routing profiles')
                active.add(match)
        result[key] = row
    return result


def recommend(facts, policy=None):
    """Only positive, evidenced opportunities should leave Main."""
    if not isinstance(facts, dict):
        raise v.Conflict('Expected an object describing the work')
    solo = {'route': 'main', 'grants_authority': False}
    if facts.get('owner') in ('user_directed', 'specialist'):
        return dict(solo, route=facts['owner'], reason='designated_owner')
    if facts.get('benefit') == 'explicit_pair':
        return dict(solo, route='executor', reason='explicit_pair')
    if any(facts.get(k) is not True for k in ('independent', 'checkable', 'worth_handoff')):
        return dict(solo, reason='keep_local')
    benefit = facts.get('benefit')
    if benefit in PAIRED:
        return dict(solo, route='executor', reason=benefit)
    if benefit not in FRESH:
        return dict(solo, reason='no_specific_gain')
    if facts.get('native_authorized') is not True:
        return dict(solo, reason='no_native_authority')
    if facts.get('native_available') is not True:
        return dict(solo, reason='native_unconfirmed')
    for row in (profiles() if policy is None else policy).values():
        if (row['status'] == 'active' and row['main'] == facts.get('main')
                and benefit in row['benefits']):
            if facts.get('worker', row['worker']) != row['worker']:
                return dict(solo, reason='different_worker')
            return dict(solo, route='subagent', profile=row['id'], worker=row['worker'], reason=benefit)
    return dict(solo, reason='no_benchmark_match')


def pending(task):
    return {key: job['state'] for key, job in task.get('workers', {}).items()
            if job['state'] in ('launching', 'bound')}


def reviewed(task):
    jobs = task.get('workers')
    return bool(jobs) and all(job['state'] == 'reviewed' for job in jobs.values())


def required(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise v.Conflict('Provide a short ' + label)
    return value


def prepare(task, op, info, binding):
    recommendation = recommend(op)
    if recommendation['route'] != 'subagent' or op.get('profile') != recommendation['profile']:
        raise v.Conflict('No matching active native route. Check profile, benefit and host support')
    if not op.get('evidence'):
        raise v.Conflict('Reference native delegation authority and capability')
    task['routing'].update(profile=recommendation['profile'], main=op['main'],
                           worker=recommendation['worker'], benefit=op['benefit'],
                           batch=required(op.get('batch'), 'independent batch'),
                           check=required(op.get('check'), 'independent acceptance check'),
                           binding=binding, release=info['release'])
    task['workers'] = {}
    task.pop('outcome_check', None)


def change(job_op, task, tasks, info, binding, evidence, candidate):
    """Called inside the versioned commitment lock. One reservation per native call."""
    routing = task.get('routing') or {}
    if routing.get('route') != 'subagent' or not evidence:
        raise v.Conflict('Native work requires a subagent route and evidence')
    jobs = task['workers']
    key = v.checked_id(job_op.get('job'), 'job')
    action = job_op['action']
    if action == 'worker_launch':
        from recovery import continuation
        step = continuation(info, tasks)
        if (task['state'] != 'open' or info['session']['mode'] != 'build'
                or step.get('task_id') != job_op['task_id']
                or step['action'] not in ('continue', 'verify_requested_outcome', 'check_subagents')
                or info['session']['checkpoint']['phase'] != 'in_progress'
                or routing['binding'] != binding or routing['release'] != info['release']):
            raise v.Conflict('Reconcile current build, release and native work first')
        if any((r.get('packet') and r['packet']['state'] != 'reviewed') or
               (r is not task and pending(r)) for r in tasks.values()):
            raise v.Conflict('Reconcile other assignments first')
        if key in jobs or 'launching' in pending(task).values():
            raise v.Conflict('Reconcile the earlier launch. Never retry an uncertain spawn')
        if any(event.get('job') == key for event in task['history']):
            raise v.Conflict('Choose a new job ID')
        if jobs and (routing['benefit'] != 'parallel' or any(
                j['state'] not in ('bound', 'reviewed') for j in jobs.values())):
            raise v.Conflict('Only independent parallel reads can share this route')
        if job_op.get('worker') != routing['worker']:
            raise v.Conflict('Explicit native model and effort must match the profile')
        scope = required(job_op.get('scope'), 'unique job scope')
        if any(j['scope'] == scope for j in jobs.values()):
            raise v.Conflict('Repeated scope')
        access = job_op.get('access', 'read')
        if access not in ('read', 'edit') or (access == 'edit' and (
                info['lanes'] or routing['benefit'] == 'parallel')):
            raise v.Conflict('Parallel and multi-lane native jobs are read-only')
        if any(j.get('observed') not in (None, routing['worker']) for j in jobs.values()):
            raise v.Conflict('Reconcile mismatched native models before another launch')
        jobs[key] = {'state': 'launching', 'scope': scope, 'access': access,
                     'candidate': candidate(info['worktree'])}
    else:
        job = jobs.get(key)
        if not job or job['state'] not in ('launching', 'bound'):
            raise v.Conflict('No outstanding native job')
        if action == 'worker_bound':
            if job['state'] != 'launching':
                raise v.Conflict('Already bound')
            identity = required(job_op.get('agent_id'), 'native worker identity')
            if (any(identity in (p.get('main_thread'), p.get('executor_thread')) for p in
                    ([info['pair']] if not info['lanes'] else
                     v.read_lanes(Path(info['common_dir']))['lanes'].values()))
                    or any(event.get('agent_id') == identity for t in tasks.values() for event in t['history'])):
                raise v.Conflict('Expected a fresh native identity')
            observed = job_op.get('observed')
            if observed is not None:
                v.validate_executor(observed)
            job.update(state='bound', agent_id=identity, observed=observed)
        elif action == 'worker_stopped':
            if (job.get('agent_id') != job_op.get('agent_id') or
                    job_op.get('disposition') not in ('never_started', 'stopped') or
                    (job['state'] == 'bound') != (job_op['disposition'] == 'stopped')):
                raise v.Conflict('Verify actual stop or confirmed non-launch for this job')
            job.update(state='stopped', disposition=job_op['disposition'])
        elif action == 'worker_review':
            from recovery import continuation
            if continuation(info, tasks)['action'] != 'check_subagents':
                raise v.Conflict('Reconcile the current task and outstanding launches before review')
            if (job['state'] != 'bound' or job.get('agent_id') != job_op.get('agent_id')
                    or job.get('observed') not in (None, routing['worker'])):
                raise v.Conflict('Reconcile native identity or model mismatch')
            if (task['state'] != 'open' or binding != routing['binding']
                    or info['session']['mode'] != 'build'
                    or (info['session'].get('checkpoint') or {}).get('task_id') != job_op['task_id']):
                raise v.Conflict('Reconcile the original build before accepting a return')
            observed = candidate(info['worktree'])
            if job_op.get('candidate') != observed or (job['access'] == 'read' and observed != job['candidate']):
                raise v.Conflict('Stale native return or changed read target')
            job.update(state='reviewed', review=required(job_op.get('review'), 'independent review'),
                       receipt=required(job_op.get('receipt'), 'native return receipt'), candidate=observed)
        else:
            raise v.Conflict('Unknown native action')
    task.pop('outcome_check', None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(recommend(v.load_json(Path(args.input)))))
    except (v.Conflict, ValueError, OSError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        sys.exit(1)

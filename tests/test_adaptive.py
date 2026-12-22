"""Run the real routing, ledger and recovery logic without live dispatch."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_vibestack
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'))
from pilot_fixture import select, allow
import vibestack as v
import routing
import workflow as w
import recovery
import outcomes

PROFILE = next(r for r in routing.profiles().values() if r['status'] == 'active')
MAIN = PROFILE['main']
WORKER = PROFILE['worker']
FACTS = dict(benefit='context', independent=True, checkable=True, worth_handoff=True,
             main=MAIN, native_authorized=True, native_available=True)


class PolicyTests(unittest.TestCase):
    def test_main_by_default_no_model_guessing(self):
        self.assertEqual(routing.recommend({})['route'], 'main')
        for field in FACTS:
            facts = dict(FACTS)
            del facts[field]
            self.assertEqual(routing.recommend(facts)['route'], 'main')
        for field in ('native_authorized', 'native_available', 'independent', 'checkable', 'worth_handoff'):
            self.assertEqual(routing.recommend(dict(FACTS, **{field: 1}))['route'], 'main')
        for key in ('main', 'worker'):
            self.assertEqual(routing.recommend(dict(FACTS, **{key: dict(MAIN, thinking='low')}))['route'], 'main')
        for benefit in routing.FRESH:
            rec = routing.recommend(dict(FACTS, benefit=benefit))
            self.assertEqual(rec['route'], 'subagent')
            self.assertFalse(rec['grants_authority'])
        for benefit in routing.PAIRED:
            self.assertEqual(routing.recommend(dict(FACTS, benefit=benefit))['route'], 'executor')
        self.assertEqual(routing.recommend(dict(FACTS, owner='specialist'))['route'], 'specialist')

    def test_candidate_has_no_automatic_promotion(self):
        future = dict(PROFILE, id='new', status='candidate',
                      main=dict(MAIN, model='future-main'), worker=dict(WORKER, model='future-worker'),
                      benefits=['batch'])
        data = {'version': 1, 'profiles': [PROFILE, future]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'profiles.json'
            def read():
                path.write_text(json.dumps(data))
                return routing.profiles(path)
            facts = dict(FACTS, main=future['main'], benefit='batch')
            self.assertEqual(routing.recommend(facts, read())['route'], 'main')
            future['status'] = 'active'
            self.assertEqual(routing.recommend(facts, read())['worker'], future['worker'])
            self.assertEqual(routing.recommend(dict(facts, benefit='context'), read())['route'], 'main')
            future['main'] = MAIN
            with self.assertRaises(v.Conflict):
                read()
            future['status'] = 'retired'
            future['benchmark'] = ''
            with self.assertRaises(v.Conflict):
                read()


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        fixture = test_vibestack.VibestackTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.path = fixture.repo
        self.root = str(self.path)
        self.version = 0
        v.install(self.root, 'main-1', 'worker-1', 'local')
        v.set_session(self.root, 'main-1', 'build', 'Reconcile')
        self.op('add', objective='Reconcile', authority='Requested by user')
        select(self.root)

    def op(self, action, **settings):
        op = dict(action=action, task_id='task1', evidence=['Fixture receipt'], **settings)
        result = w.mutate(self.root, 'main-1', self.version, op)
        self.version = result['version']
        return result['tasks']['task1']

    def fresh(self, **changes):
        return self.op('route', route='subagent', reason='Large source, short report',
                       profile=PROFILE['id'], batch='Find unmatched rows', check='Compare totals',
                       **dict(FACTS, **changes))

    def start(self, key='rows'):
        return self.op('worker_launch', job=key, scope='Read ' + key, worker=WORKER)

    def close(self):
        self.op('document', document_id='guide', state='not_needed', next_action='None')
        return self.op('state', state='done', outcome_check=dict(surface='Reconcile', basis='direct', readback=dict(surface='Reconcile', source='Fixture reader'),
                       observed='Every row matched', coverage='full', verdict='yes'))

    def test_main_no_worker_setup_or_exception(self):
        task = self.op('route', route='main', reason='One local command verifies all 50 rows')
        self.assertIsNone(task['packet'])
        self.assertEqual(w.dispatch_check(self.root, 'main-1', 'task1')['next'], 'respect_current_owner')
        self.assertEqual(self.close()['state'], 'done')
        self.assertTrue(v.status(self.root, 'main-1')['executor_optional'])

    def test_authority_and_benefit_guards(self):
        with self.assertRaises(v.Conflict):
            self.op('route', route='executor', reason='Multiple files', benefit='batch')
        with self.assertRaises(v.Conflict):
            self.fresh(checkable=False)
        self.fresh()
        with self.assertRaises(v.Conflict):
            self.op('worker_launch', job='a', scope='A', worker=MAIN)
        with self.assertRaises(v.Conflict):
            self.close()
        v.set_session(self.root, 'main-1', 'off', None)
        with self.assertRaises(v.Conflict):
            self.start()

    def test_parallel_lifecycle_and_recovery(self):
        self.fresh(benefit='parallel')
        self.start()
        def step():
            return recovery.resume_next(self.root, 'main-1')['action']
        self.assertEqual(step(), 'reconcile_subagents')
        with self.assertRaises(v.Conflict):
            self.start()
        with self.assertRaises(v.Conflict):
            self.op('worker_bound', job='rows', agent_id='worker-1')
        self.op('worker_bound', job='rows', agent_id='/root/rows', observed=WORKER)
        self.assertEqual(step(), 'check_subagents')
        self.start('totals')
        with self.assertRaises(v.Conflict):
            self.op('worker_bound', job='totals', agent_id='/root/rows')
        self.op('worker_bound', job='totals', agent_id='/root/totals')
        self.assertEqual(w.dispatch_check(self.root, 'main-1', 'task1')['next'], 'reconcile_subagents')
        with self.assertRaises(v.Conflict):
            self.op('route', route='main', reason='Unfinished child')
        target = w.candidate(self.root)
        def review(job, agent):
            return self.op('worker_review', job=job, agent_id=agent, candidate=target,
                           review='Compared to source', receipt='Host return')
        with self.assertRaises(v.Conflict):
            review('rows', '/root/totals')
        review('rows', '/root/rows')
        with self.assertRaises(v.Conflict):
            self.close()
        (self.path/'extra').write_text('new')
        with self.assertRaises(v.Conflict):
            review('totals', '/root/totals')
        (self.path/'extra').unlink()
        review('totals', '/root/totals')
        self.assertEqual(self.close()['state'], 'done')
        self.assertEqual(v.status(self.root, 'main-1')['pair']['executor_thread'], 'worker-1')

    def test_failed_native_work_is_reconciled_before_changing_route(self):
        self.fresh()
        self.start()
        self.op('worker_bound', job='rows', agent_id='child', observed=MAIN)
        with self.assertRaises(v.Conflict):
            self.op('worker_review', job='rows', agent_id='child', candidate=w.candidate(self.root),
                    review='Wrong model', receipt='Return')
        with self.assertRaises(v.Conflict):
            self.op('worker_stopped', job='rows', disposition='never_started')
        self.op('worker_stopped', job='rows', agent_id='child', disposition='stopped')
        with self.assertRaises(v.Conflict):
            self.close()
        self.op('route', route='main', reason='Rework after mismatched model')
        self.assertEqual(self.close()['state'], 'done')

    def test_write_is_explicit_and_parallel_jobs_are_read_only(self):
        self.fresh(benefit='parallel')
        with self.assertRaises(v.Conflict):
            self.op('worker_launch', job='write', scope='Edit one test', worker=WORKER, access='edit')
        self.fresh(benefit='batch')
        self.op('worker_launch', job='write', scope='Edit one test', worker=WORKER, access='edit')
        self.op('worker_bound', job='write', agent_id='worker2', observed=WORKER)
        (self.path/'tracked.txt').write_text('solution')
        self.op('worker_review', job='write', agent_id='worker2', candidate=w.candidate(self.root),
                review='Tested fix', receipt='Bound worker result')
        self.assertEqual(self.close()['state'], 'done')

    def test_cancel_does_not_erase_a_launch(self):
        self.fresh()
        self.start()
        self.op('state', state='cancelled')
        self.assertEqual(w.summary(self.root, 'main-1')['pending_count'], 1)
        self.assertEqual(recovery.resume_next(self.root, 'main-1')['action'], 'reconcile_cancelled_worker')
        self.op('worker_stopped', job='rows', disposition='never_started')
        self.assertEqual(w.summary(self.root, 'main-1')['pending_count'], 0)

    def test_delivery_race_requires_actual_receipt(self):
        v.set_executor(self.root, WORKER['model'], WORKER['thinking'])
        allow(self.root)
        self.op('route', route='executor', benefit='shared_state', reason='Resume prior imports')
        self.op('assign', packet_id='p', worktree=self.root)
        self.assertIn('delivery-check', recovery.context(self.root, 'worker-1'))
        def check(**options):
            return recovery.delivery_check(self.root, 'worker-1', 'task1', 'p', **options)['action']
        self.assertEqual(check(timeout=0), 'hold')
        with patch.object(recovery.time, 'sleep', side_effect=lambda _:
                          self.op('packet_state', packet_id='p', state='sent')):
            self.assertEqual(check(), 'check_assignment')
        self.assertEqual(recovery.delivery_check(self.root, 'worker-1', 'task1', 'other')['action'], 'hold')
        self.op('packet_state', packet_id='p', state='uncertain')
        self.assertEqual(check(), 'hold')
        v.set_session(self.root, 'main-1', 'off', None)
        self.assertEqual(check(), 'hold')


class OutcomeTests(unittest.TestCase):
    def row(self, origin='x', result='pass', route='main'):
        ok = result == 'pass'
        components = [dict(id=origin, role='main', basis='actual_charge', amount=3, evidence='usage')]
        if route != 'main':
            components.append(dict(id=origin+'-w', role='executor', basis='actual_charge', amount=1, evidence='worker'))
        data = dict(origin=origin, workload='reports', route=route, verified=ok, reviewed=ok, safe=True,
                    first_pass=ok, elapsed_seconds=10, main_input=123, interventions=0,
                    cost=dict(currency='CRD', coverage_complete=True, components=components))
        return dict(result=result, evidence=['verified'], metrics=dict(outcome=data),
                    candidate=dict(vibestack_digest='a'*64), models=dict(main=MAIN))

    def test_failures_cost_money(self):
        a = self.row()
        b = self.row('y', 'fail', 'subagent')
        result = outcomes.report([a,b,dict(metrics={})])
        self.assertEqual(result['legacy_skipped'], 1)
        self.assertEqual(len(result['groups']), 2)
        self.assertEqual(result['summary']['cost_per_accepted'], 7)
        self.assertEqual(result['summary']['cost_by_role']['executor'], 1)
        self.assertEqual(result['summary']['unobserved_worker'], 1)
        self.assertIsNone(outcomes.report([b])['summary']['cost_per_accepted'])

    def test_unpriced_or_mixed_costs_never_become_savings(self):
        a = self.row()
        b = self.row('y', route='executor')
        c = b['metrics']['outcome']['cost']
        c['currency'] = 'USD'
        self.assertIsNone(outcomes.report([a,b])['summary']['total_cost'])
        c['currency'] = 'CRD'
        c['components'].pop()
        self.assertIsNone(outcomes.report([a,b])['summary']['cost_per_accepted'])
        del b['metrics']['outcome']['cost']
        self.assertIsNone(outcomes.report([a,b])['summary']['total_cost'])
        b['metrics']['outcome']['interventions'] = -1
        with self.assertRaises(v.Conflict):
            outcomes.validate(b)

    def test_installed_record_validates_before_write(self):
        fixture = test_vibestack.VibestackTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        root = str(fixture.repo)
        v.install(root, 'main-1', None, 'local')
        item = self.row()
        item.update(run_id='task-result', case_id='task', mode='build',
                    recorded_at='2026-12-13T13:00:00Z', expected='Eight', observed='Eight', follow_up=None)
        item['candidate'].update(project_revision='abc', worktree=root)
        path = fixture.base/'record.json'
        item['metrics']['outcome']['elapsed_seconds'] = -1
        path.write_text(json.dumps(item))
        with self.assertRaises(v.Conflict):
            v.record(root, str(path))
        item['metrics']['outcome']['elapsed_seconds'] = 3
        path.write_text(json.dumps(item))
        saved = json.loads(Path(v.record(root, str(path))['path']).read_text())
        self.assertEqual(outcomes.report([saved])['summary']['cost_per_accepted'], 3)

    def test_review_and_deduplication(self):
        a = self.row(route='subagent')
        b = copy.deepcopy(a)
        with self.assertRaises(ValueError):
            outcomes.report([a,b])
        b['metrics']['outcome']['origin'] = 'different'
        with self.assertRaises(ValueError):
            outcomes.report([a,b])
        b['metrics']['outcome']['reviewed'] = False
        with self.assertRaises(v.Conflict):
            outcomes.validate(b)
        b['metrics']['outcome'].update(reviewed=True, rework=1)
        with self.assertRaises(v.Conflict):
            outcomes.validate(b)

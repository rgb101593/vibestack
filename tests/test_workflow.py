import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import test_vibestack
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/vibeon/scripts'))
import vibestack as v
import workflow as w
import recovery as r
import cost
from pilot_fixture import allow, select

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.f=test_vibestack.VibestackTests();self.f.setUp();self.root=str(self.f.repo)
        v.install(self.root,'main-1','worker-1','local');self.version=0
    def tearDown(self):self.f.tearDown()
    def update(self,action,**kw):
        result=w.mutate(self.root,'main-1',self.version,{'action':action,'task_id':'task1',**kw});self.version=result['version'];return result
    def add(self):self.update('add',objective='Fix requested heading',authority='Explicit user request turn1')

    def test_dispatch_check_scopes_first_choice_task_permission_and_preference(self):
        self.add()
        check = lambda task_id='task1': w.dispatch_check(self.root, 'main-1', task_id)['next']
        self.assertEqual(check(), 'resolve_scope_or_state')
        v.set_session(self.root, 'main-1', 'build', 'Test imports')
        self.assertEqual(check(), 'reconcile_current')
        select(self.root)
        self.assertEqual(check(), 'resolve_executor_setup')
        v.set_executor(self.root, 'fixture-model', 'high')
        self.assertEqual(check(), 'offer_three_choices')
        self.update('dispatch_once', evidence=['User turn authorizing this task only'])
        self.update('add', task_id='task2', objective='Second import', authority='Another request')
        self.assertEqual(check(), 'use_task_permission')
        self.assertEqual(check('task2'), 'reconcile_current')
        select(self.root, 'task2')
        self.assertEqual(check('task2'), 'offer_three_choices')
        select(self.root)
        v.set_dispatch_preference(self.root, 'main-1', 'ask', 'Ask for each future assignment')
        self.assertEqual(check(), 'ask_for_task')
        self.update('dispatch_once', evidence=['User agreed to send this assignment'])
        self.assertEqual(check(), 'use_task_permission')
        select(self.root, 'task2')
        self.assertEqual(check('task2'), 'ask_for_task')
        with self.assertRaisesRegex(v.Conflict, 'settings changed'):
            v.set_dispatch_preference(self.root, 'main-1', 'standing', 'User confirmed pair', expected_executor={})
        self.assertEqual(check('task2'), 'ask_for_task')
        allow(self.root)
        self.assertEqual(check('task2'), 'use_standing')
        self.update('route', task_id='task2', route='user_directed', reason='User retained this work in Main', evidence=['Newer user instruction'])
        self.assertEqual(check('task2'), 'respect_current_owner')
        common = self.f.common
        replacement = dict(v.pair_for(common, 'main-1'), executor_thread='different-worker')
        with self.assertRaisesRegex(v.Conflict, 'pair changed'):
            v.set_dispatch_preference(self.root, 'main-1', 'standing', 'Mismatch', expected_pair=replacement)
        v.bind_pair(common, 'main-1', replacement)
        select(self.root)
        self.assertEqual(check(), 'offer_three_choices')
        select(self.root, 'task2')
        self.assertEqual(check('task2'), 'respect_current_owner')

    def test_split_current_barrier_and_busy_worker(self):
        self.assign()
        self.update('add', task_id='mixed', objective='Rehearse and release', authority='User requested checks')
        select(self.root, 'mixed')
        next_step = w.dispatch_check(self.root, 'main-1', 'mixed')
        self.assertEqual(next_step, {'next': 'reconcile_packet', 'task_id': 'task1', 'packet_id': 'packet1'})
        def route(owner, **fields):
            return self.update('route', task_id='mixed', route=owner, reason='Production change', **fields)
        with self.assertRaisesRegex(v.Conflict, 'no independent'):
            route('main_decision')
        with self.assertRaisesRegex(v.Conflict, 'availability barrier'):
            route('main_unavailable', barrier='busy')
        with self.assertRaisesRegex(v.Conflict, 'already authorized'):
            route('main_unavailable', barrier='authority', evidence=['Unrelated former task'])
        route('main_unavailable', barrier='busy', evidence=['Worker has the first packet'])
        with self.assertRaises(v.Conflict):
            route('executor', benefit='shared_state', evidence=['Prior fixture run in paired chat'], executor_batch='Fixture tests')
        ledger = route('executor', benefit='shared_state', evidence=['Prior fixture run in paired chat'], executor_batch='Fixture tests', main_keeps='Approve live change')
        self.assertEqual(ledger['tasks']['mixed']['routing']['main_keeps'], 'Approve live change')
        self.assertEqual(ledger['tasks']['mixed']['history'][-2]['barrier'], 'busy')
        with self.assertRaisesRegex(v.Conflict, 'must be reconciled'):
            self.update('assign', task_id='mixed', packet_id='new', worktree=self.root)
        self.assertIsNone(w.read(self.root, 'main-1')['tasks']['mixed']['packet'])

    def test_each_new_split_needs_a_reviewed_packet_for_that_batch(self):
        self.add()
        v.set_executor(self.root, 'fixture-model', 'high')
        v.set_session(self.root, 'main-1', 'build', 'Check both stages')
        def split(batch):
            self.update('route', route='executor',benefit='shared_state',evidence=['Prior fixture run in paired chat'], reason='Offline checks before approval',
                        executor_batch=batch, main_keeps='Live approval and independent review')
        allow(self.root)
        select(self.root)
        split('First fixture matrix')
        self.update('assign', packet_id='first', worktree=self.root)
        with self.assertRaisesRegex(v.Conflict, 'existing executor assignment'):
            split('Next fixture matrix')
        self.update('packet_state', packet_id='first', state='sent', evidence=['Native delivery'])
        result = {'task_id':'task1', 'packet_id':'first', 'thread_id':'worker-1',
                  'worktree':str(Path(self.root).resolve()), 'candidate':w.candidate(self.root)}
        self.version = w.verify_return(self.root, 'main-1', 'task1', self.version, result)['version']
        self.update('review', evidence=['Main verified first matrix'])
        split('Next fixture matrix')
        self.update('document', document_id='docs', state='not_needed', next_action='None', evidence=['Fixture only'])
        with self.assertRaisesRegex(v.Conflict, 'current split'):
            self.update('state', state='done', outcome_check=self.heading_check(), evidence=['Earlier packet'])
        ledger = self.update('assign', packet_id='second', worktree=self.root)
        self.assertEqual(ledger['tasks']['task1']['routing']['packet_id'], 'second')

    def heading_check(self):
        return {'surface': 'Fix requested heading', 'readback': {'surface': 'Fix requested heading', 'source': 'Main fixture view'}, 'basis': 'direct', 'coverage': 'full',
                'verdict': 'yes', 'observed': 'The requested heading appears in the rendered fixture'}

    def test_executor_route_requires_delivery_and_specialist_requires_a_return(self):
        self.add()
        self.update('document', document_id='help', state='not_needed', evidence=['No procedure change'], next_action='None')
        self.update('route', route='executor',benefit='shared_state',evidence=['Prior fixture run in paired chat'], reason='Repeat one correction over six fixtures')
        with self.assertRaisesRegex(v.Conflict, 'no reviewed assignment'):
            self.update('state', state='done', evidence=['Intent to delegate'])
        with self.assertRaisesRegex(v.Conflict, 'designated owner'):
            self.update('route', route='specialist', reason='Visual design belongs to the studio')
        self.update('route', route='specialist', reason='Visual changes belong to the studio', evidence=['Project ownership rule'])
        with self.assertRaises(v.Conflict):
            self.update('state', state='done', evidence=['Main checked the change'])
        result = self.update('state', state='done', outcome_check=self.heading_check(), evidence=['Main checked the rendered view'], owner_receipt='Studio return on this revision')
        self.assertEqual(result['tasks']['task1']['owner_receipt'], 'Studio return on this revision')

    def test_batch_cannot_use_tiny_route_and_legacy_routes_still_close(self):
        self.add()
        for fields in ({}, {'targets': 6}, {'targets': True}):
            with self.subTest(fields=fields), self.assertRaisesRegex(v.Conflict, 'one target'):
                self.update('route', route='main_tiny', reason='Repeat existing rule', **fields)
        self.update('route', route='main_tiny', targets=1, reason='One direct heading fix')
        path = self.f.common / 'vibestack/commitments/main-1.json'
        ledger = w.read(self.root, 'main-1')
        del ledger['tasks']['task1']['routing']['targets']
        path.write_text(json.dumps(ledger))
        self.update('document', document_id='help', state='not_needed', evidence=['No procedure change'], next_action='None')
        self.update('state', state='done', outcome_check=self.heading_check(), evidence=['Checked heading'])

    def test_inflight_executor_cannot_be_relabelled(self):
        self.assign()
        with self.assertRaisesRegex(v.Conflict, 'existing executor assignment'):
            self.update('route', route='main_tiny', targets=1, reason='One remaining file')
    def canaries(self):
        return [{'expected_source':'inbox','stored_parent':'inbox','current_parent':'inbox','disposition':'allow','side_effects':False},
                {'expected_source':'inbox','stored_parent':'archive','current_parent':'archive','disposition':'hold','side_effects':False}]
    def assign(self):
        self.add();self.update('route',route='executor',benefit='shared_state',evidence=['Prior fixture run in paired chat'],reason='Bounded implementation with substantial file inspection')
        v.set_executor(self.root,'gpt-6.1-terra','ultra');v.set_session(self.root,'main-1','build','Fix heading')
        allow(self.root)
        select(self.root)
        self.update('assign',packet_id='packet1',worktree=self.root)
    def test_task_switch_retains_prior_commitment_and_cas(self):
        self.add();v.set_session(self.root,'main-1','plan','New unrelated question')
        self.assertEqual(w.summary(self.root,'main-1')['pending_count'],1)
        self.assertIn('task1',r.context(self.root,'main-1'))
        with self.assertRaises(v.Conflict):w.mutate(self.root,'main-1',0,{'action':'add','task_id':'task2'})
        with self.assertRaises(v.Conflict):w.read(self.root,'worker-1')
    def test_stale_return_rejected_and_worker_recovers_assignment(self):
        self.assign();self.assertIn('packet1',r.context(self.root,'worker-1'))
        good={'task_id':'task1','packet_id':'packet1','thread_id':'worker-1','worktree':str(Path(self.root).resolve()),'candidate':w.candidate(self.root)}
        with self.assertRaises(v.Conflict):w.verify_return(self.root,'main-1','task1',self.version,good)
        with self.assertRaises(v.Conflict):self.update('packet_state',packet_id='packet1',state='sent')
        self.update('packet_state',packet_id='packet1',state='sent',evidence=['native delivery receipt'])
        for key,value in [('task_id','monday-old'),('packet_id','old'),('thread_id','other'),('worktree','/tmp')]:
            with self.assertRaises(v.Conflict):w.verify_return(self.root,'main-1','task1',self.version,{**good,key:value})
        result=w.verify_return(self.root,'main-1','task1',self.version,good);self.version=result['version']
        (Path(self.root)/'new-file.txt').write_text('changed after return')
        with self.assertRaises(v.Conflict):self.update('review',evidence=['independent review'])
        good['candidate']=w.candidate(self.root);self.version=w.verify_return(self.root,'main-1','task1',self.version,good)['version']
        self.update('review',evidence=['matching current candidate independently reviewed'])
    def test_no_second_packet_or_silent_replacement(self):
        self.assign()
        with self.assertRaises(v.Conflict):self.update('assign',packet_id='packet2',worktree=self.root)
        w.mutate(self.root,'main-1',self.version,{'action':'add','task_id':'task2','objective':'Next task','authority':'user turn2'})
        self.version+=1
        w.mutate(self.root,'main-1',self.version,{'action':'route','task_id':'task2','route':'executor','benefit':'shared_state','evidence':['Prior fixture run in paired chat'],'reason':'bounded'})
        self.version+=1
        with self.assertRaises(v.Conflict):w.mutate(self.root,'main-1',self.version,{'action':'assign','task_id':'task2','packet_id':'packet2','worktree':self.root})
    def test_legacy_return_can_record_delivery_without_losing_return(self):
        self.assign();self.update('packet_state',packet_id='packet1',state='sent',evidence=['delivery'])
        good={'task_id':'task1','packet_id':'packet1','thread_id':'worker-1','worktree':str(Path(self.root).resolve()),'candidate':w.candidate(self.root)}
        self.version=w.verify_return(self.root,'main-1','task1',self.version,good)['version']
        path=self.f.repo/'.git/vibestack/commitments/main-1.json'
        legacy=w.read(self.root, 'main-1');del legacy['tasks']['task1']['packet']['delivery_evidence']
        path.write_text(json.dumps(legacy))
        with self.assertRaises(v.Conflict):self.update('review',evidence=['independent review'])
        row=self.update('packet_state',packet_id='packet1',state='sent',evidence=['observed native return'])
        self.assertEqual('returned',row['tasks']['task1']['packet']['state'])
        self.update('review',evidence=['independent review'])
    def test_documentation_not_complete_at_queue(self):
        self.add();self.update('route',route='main_tiny', targets=1,reason='one small heading change')
        with self.assertRaises(v.Conflict):self.update('state',state='done',evidence=['app passed'])
        for state in ['needed','drafting','review','accepted','queued']:
            self.update('document',document_id='living-docs',state=state,next_action='Continue documentation',source_revision='a'*40,publication_job='job1',evidence=['receipt'])
        with self.assertRaises(v.Conflict):self.update('state',state='done',evidence=['queued is not delivered'])
        with self.assertRaises(v.Conflict):self.update('document',document_id='living-docs',state='published',next_action='Close',evidence=['no actual readback'])
        self.update('document',document_id='living-docs',state='published',next_action='No further work',readback_receipt='verified-current-package.json',evidence=['readback reviewed'])
        self.update('state',state='done',outcome_check=self.heading_check(), evidence=['app and docs verified'])
        self.assertEqual(w.summary(self.root,'main-1')['pending_count'],0)
    def test_off_does_not_clear_commitments(self):
        self.add();v.set_session(self.root,'main-1','off',None)
        self.assertEqual(w.summary(self.root,'main-1')['pending_count'],1)
        self.assertEqual(r.context(self.root,'main-1'),'')
    def test_assign_requires_model_route_and_build(self):
        self.add()
        with self.assertRaises(v.Conflict):self.update('assign',packet_id='packet',worktree=self.root)
    def test_symlink_ledger_parent_refused(self):
        target=self.f.repo/'.git/vibestack/commitments';target.symlink_to(self.f.repo)
        with self.assertRaises(v.Conflict):self.add()

    def test_business_acceptance_blocks_failure_week_mismatch_and_widening(self):
        self.add(); self.update('route',route='main_tiny', targets=1,reason='bounded test')
        self.update('document',document_id='docs',state='not_needed',next_action='none',evidence=['no documentation impact'])
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')
        checks={key:{'status':'verified','evidence':key+' receipt'} for key in ('transport','content','first_cycle')}
        checks['first_cycle']={'status':'pending','evidence':'first scheduled run has not occurred'}
        intended={'start':'2026-11-23','end':'2026-11-29'};old={'start':'2026-11-16','end':'2026-11-22'}
        self.update('acceptance',mode='scheduled',category='weekly_gl',checks=checks,intended_week=intended,workbook_week=old)
        with self.assertRaises(v.Conflict):self.update('state',state='done',evidence=['transport passed'])
        checks['first_cycle']={'status':'verified','evidence':'actual first run receipt'}
        self.update('acceptance',mode='scheduled',category='weekly_gl',checks=checks,intended_week=intended,workbook_week=old)
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')
        with self.assertRaises(v.Conflict):self.update('acceptance',mode='scheduled',category='weekly_gl',checks=checks,intended_week=old,workbook_week=old)
        self.update('acceptance',mode='scheduled',category='weekly_gl',checks=checks,intended_week=intended,workbook_week=intended)
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')
        facts = dict(destination='Weekly folder', format='xlsx', delivery_date='2026-11-30')
        self.update('requirements', requirements=facts, evidence=['Scheduled request'])
        check = self.heading_check()
        check['readback']['facts'] = facts
        self.update('outcome', outcome_check=check, evidence=['Reader file inspection'])
        self.assertTrue(w.guard_widen(self.root,'main-1','task1')['eligible'])
        self.assertEqual(3,len(w.read(self.root,'main-1')['tasks']['task1']['acceptance_history']))
        self.update('state',state='done',evidence=['actual outcome reviewed'])

    def test_acceptance_scope_cannot_remove_guards(self):
        self.add()
        checks={k:{'status':'failed','evidence':'not yet resolved'} for k in ('transport','content','first_cycle','source_history')}
        self.update('acceptance',mode='scheduled',category='deals_recovery',checks=checks)
        weaker={k:{'status':'verified','evidence':'observation'} for k in ('transport','content','outcome')}
        with self.assertRaises(v.Conflict):self.update('acceptance',mode='non_scheduled',category='general',checks=weaker)
        self.assertEqual('failed',w.read(self.root,'main-1')['tasks']['task1']['acceptance']['checks']['source_history']['status'])
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')

    def test_week_period_pending_and_invalid_placeholders(self):
        self.add()
        checks={k:{'status':'pending','evidence':'not observed yet'} for k in ('transport','content','first_cycle')}
        self.update('acceptance',mode='scheduled',category='weekly_gl',checks=checks,intended_week=None,workbook_week=None)
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')
        checks={k:{'status':'verified','evidence':'observed'} for k in checks}
        for period in ('unknown', {'start':'unknown','end':'unknown'}, {'start':'2026-11-23','end':'2026-11-28'}, None):
            with self.assertRaises(v.Conflict):self.update('acceptance',mode='scheduled',category='weekly_gl',checks=checks,intended_week=period,workbook_week=period)
        with self.assertRaises(v.Conflict):self.update('acceptance',mode='non_scheduled',category='general',checks={k:{'status':'verified','evidence':'x'} for k in ('transport','content','outcome')})

    def test_non_delivery_acceptance_with_reason(self):
        self.add()
        checks={'transport':{'status':'not_applicable','evidence':'No file is delivered for this change'},
                'content':{'status':'verified','evidence':'actual content inspected'},'outcome':{'status':'verified','evidence':'actual outcome observed'}}
        self.update('acceptance',mode='non_scheduled',category='general',checks=checks)
        self.assertTrue(w.guard_widen(self.root,'main-1','task1')['eligible'])
        checks['transport']={'status':'verified','evidence':'later transport'}
        with self.assertRaises(v.Conflict):self.update('acceptance',mode='non_scheduled',category='general',checks=checks)

    def test_deals_requires_history_check_and_nonscheduled_outcome(self):
        self.add()
        checks={k:{'status':'verified','evidence':k+' observation'} for k in ('transport','content','outcome','source_history')}
        checks['source_history']['status']='failed'
        self.update('acceptance',mode='non_scheduled',category='deals_recovery',checks=checks)
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')
        checks['source_history']={'status':'verified','evidence':'historical source mismatch reconciled'}
        self.update('acceptance',mode='non_scheduled',category='deals_recovery',checks=checks,source_canaries=self.canaries())
        self.assertTrue(w.guard_widen(self.root,'main-1','task1')['eligible'])

    def test_deals_requires_read_only_canaries_and_preserves_acted_mismatch(self):
        self.add();self.update('route',route='main_tiny', targets=1,reason='bounded test')
        self.update('document',document_id='docs',state='not_needed',next_action='none',evidence=['no impact'])
        checks={k:{'status':'verified','evidence':k+' inspected'} for k in ('transport','content','outcome','source_history')}
        self.update('acceptance',mode='non_scheduled',category='deals_recovery',checks=checks)
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')
        with self.assertRaises(v.Conflict):self.update('state',state='done',evidence=['string alone is insufficient'])
        self.update('acceptance',mode='non_scheduled',category='deals_recovery',checks=checks,source_canaries=self.canaries()[:1])
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')
        rows=self.canaries();rows[1]['side_effects']=True
        self.update('acceptance',mode='non_scheduled',category='deals_recovery',checks=checks,source_canaries=rows)
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')
        self.update('acceptance',mode='non_scheduled',category='deals_recovery',checks=checks,source_canaries=self.canaries())
        with self.assertRaises(v.Conflict):self.update('state',state='done',evidence=['later observation cannot erase prior effects'])
        self.update('acceptance',mode='non_scheduled',category='deals_recovery',checks=checks,source_canaries=self.canaries(),remediation_evidence='Side effects corrected and independently reviewed at receipt 42')
        self.assertTrue(w.guard_widen(self.root,'main-1','task1')['eligible'])
        self.update('state',state='done',outcome_check=self.heading_check(), evidence=['fresh canaries and remediation independently reviewed'])
        self.assertTrue(w.read(self.root,'main-1')['tasks']['task1']['acceptance_history'][2]['source_canaries'][1]['side_effects'])

    def test_deals_mismatch_allow_blocks_even_if_parents_agree(self):
        self.add()
        checks={k:{'status':'verified','evidence':'observation'} for k in ('transport','content','outcome','source_history')}
        rows=self.canaries();rows[1]['disposition']='allow'
        self.update('acceptance',mode='non_scheduled',category='deals_recovery',checks=checks,source_canaries=rows,remediation_evidence='claimed remediation cannot excuse current failure')
        with self.assertRaises(v.Conflict):w.guard_widen(self.root,'main-1','task1')

    def test_pre_report_observes_issue_and_exposes_outstanding(self):
        self.add();self.update('issue',url='https://github.com/example/repo/issues/1',state='open',evidence=['created'])
        self.update('document',document_id='docs',state='needed',next_action='draft',evidence=['impact'])
        original=w.subprocess.check_output
        def observed(command,**kwargs):
            if command[0]=='gh': return b'{"html_url":"https://github.com/example/repo/issues/1","state":"closed"}'
            return original(command,**kwargs)
        with patch.object(w.subprocess,'check_output',side_effect=observed):
            report=w.pre_report(self.root,'main-1','task1')
        self.assertEqual('open',report['recorded_issue']['state'])
        self.assertEqual('closed',report['observed_issue']['state'])
        self.assertTrue(report['issue_mismatch'])
        self.assertIn('docs',report['outstanding'][0]['documentation'])
        def offline(command,**kwargs):
            if command[0]=='gh': raise OSError('offline')
            return original(command,**kwargs)
        with patch.object(w.subprocess,'check_output',side_effect=offline):
            self.assertEqual('unknown',w.pre_report(self.root,'main-1','task1')['observed_issue']['state'])

    def test_declared_business_outcome_requires_acceptance(self):
        self.update('add',objective='Deliver report',authority='user request',business_outcome=True)
        self.update('route',route='main_tiny', targets=1,reason='bounded test')
        self.update('document',document_id='docs',state='not_needed',next_action='none',evidence=['no impact'])
        with self.assertRaises(v.Conflict):self.update('state',state='done',evidence=['transport alone'])

class CostTests(unittest.TestCase):
    def data(self):return {'currency':'USD','coverage_complete':True,'quality_accepted':True,'components':[{'id':'main1','role':'main','basis':'actual_charge','amount':3,'evidence':'receipt1'},{'id':'worker1','role':'executor','basis':'actual_charge','amount':1,'evidence':'receipt2'}],'baseline':{'currency':'USD','kind':'observed_comparable','amount':5,'comparable':True,'evidence':'baseline receipt'}}
    def test_cost_not_token_reduction(self):
        result=cost.evaluate(self.data());self.assertEqual(result['total'],4);self.assertEqual(result['savings_percent'],20)
    def test_negative_savings_kept(self):
        d=self.data();d['baseline']['amount']=2;self.assertEqual(cost.evaluate(d)['savings_amount'],-2)
    def test_missing_usage_not_zero(self):
        d=self.data();d['components'][1]={'id':'worker1','role':'executor','basis':'unavailable'}
        r=cost.evaluate(d);self.assertIsNone(r['total']);self.assertIsNone(r['savings_amount'])
    def test_duplicate_receipt_and_wrong_currency_refused(self):
        d=self.data();d['components'][1]['id']='main1'
        with self.assertRaises(ValueError):cost.evaluate(d)
        d=self.data();d['baseline']['currency']='EUR'
        with self.assertRaises(ValueError):cost.evaluate(d)
    def test_estimates_and_failed_quality(self):
        d=self.data();d['components'][1]={'id':'worker1','role':'executor','basis':'pricing_estimate','model':'synthetic','pricing_source':'test-only','pricing_date':'2026-11-12','evidence':'synthetic usage','rates_per_million':{'uncached_input':2,'cached_input':1,'output':4},'usage':{'uncached_input':1000000,'cached_input':1000000,'output':1000000}}
        r=cost.evaluate(d);self.assertEqual(r['total'],10);self.assertEqual(r['basis'],'pricing_estimate');self.assertFalse(r['bill_savings_proven'])
        d['quality_accepted']=False;self.assertIsNone(cost.evaluate(d)['savings_amount'])

if __name__=='__main__':unittest.main()

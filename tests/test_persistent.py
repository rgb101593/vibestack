"""Exercise the adapter in a disposable repository. No native mode or real send."""
from pathlib import Path
import json
import sys
import unittest

import test_vibestack
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'))
from pilot_fixture import allow, select, TURN
import activation
import recovery
import vibestack as v
import workflow as w


class PersistentTests(unittest.TestCase):
    def setUp(self):
        fixture = self.f = test_vibestack.VibestackTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.root = str(fixture.repo.resolve())
        v.install(self.root, 'main-1', 'worker-1', 'local')
        v.set_executor(self.root, 'fixture-model', 'high')
        self.version = 0

    def op(self, action, **data):
        result = w.mutate(self.root, 'main-1', self.version, dict(action=action, task_id='task1', **data))
        self.version = result['version']
        return result['tasks']['task1']

    def setup_build(self):
        v.set_session(self.root, 'main-1', 'build', 'Compare fixture')
        self.op('add', objective='Compare requested rows', authority='User instruction')
        self.op('route', route='executor',benefit='shared_state',evidence=['Prior fixture run in paired chat'], reason='Run offline fixture checks')
        select(self.root, stop_when='All rows match and the summary opens')

    def check(self, packet=None):
        return w.dispatch_check(self.root, 'main-1', 'task1', packet)['next']

    def assign(self):
        return self.op('assign', packet_id='a', worktree=self.root)

    def hook(self, prompt, session='main-1', **kwargs):
        event = dict(session_id=session, cwd=self.root, hook_event_name='UserPromptSubmit', prompt=prompt, **kwargs)
        return activation.hook(event, self.root, self.root).get('hookSpecificOutput', {}).get('additionalContext', '')

    def test_native_prefix_and_stripped_forms_preserve_explicit_opt_in(self):
        for prefix in ('/goal', '/persistent'):
            for cmd in ('/vibeon','/vibeon errand','$vibeon project','/vibeoff'):
                self.assertIn('explicit activation', self.hook(prefix + ' ' + cmd))
                self.assertIn('explicit activation', self.hook(cmd))
            for text in (prefix, prefix + ' do work', prefix + ' explain /vibeon',
                         prefix + ' /persistent /vibeon', prefix + 'ly /vibeon'):
                self.assertEqual('', self.hook(text))
            self.assertEqual('', self.hook(prefix + ' /vibeon', agent_id='child'))
            self.assertIn('not the registered Main', self.hook(prefix + ' /vibeon','worker-1'))
        self.assertEqual(v.status(self.root,'main-1')['session']['mode'], 'off')
        with self.assertRaises(v.Conflict):
            select(self.root, stop_when='Ready')
        self.setup_build()
        self.assertIn('All rows match', self.hook('/persistent compare rows')[:2000])

    def test_no_inferred_standing_or_assignment_bypass(self):
        self.setup_build()
        pair = v.pair_for(self.f.common, 'main-1')
        path = self.f.common/'vibestack/dispatch-policy.json'
        path.write_text(json.dumps(dict(pair=pair, policy='standing', source='Chosen model')))
        self.assertEqual('offer_three_choices', self.check())
        for fields in ({}, {'user_turn': TURN}, {'user_turn':'a complaint', 'choice':'routine_for_pair'}):
            with self.assertRaises(v.Conflict):
                v.set_dispatch_preference(self.root, 'main-1', 'standing', 'Old feedback', **fields)
        with self.assertRaisesRegex(v.Conflict, 'offer_three_choices'):
            self.assign()
        v.set_dispatch_preference(self.root, 'main-1', 'ask', 'Ask for each task')
        with self.assertRaisesRegex(v.Conflict, 'ask_for_task'):
            self.assign()
        self.op('dispatch_once', evidence=['User chose this task only'])
        self.assertEqual(self.check(), 'use_task_permission')
        self.assign()
        self.assertEqual(self.check('a'), 'use_task_permission')
        v.set_dispatch_preference(self.root, 'main-1', 'ask', 'Do not send current batch')
        self.assertEqual(self.check('a'), 'ask_for_task')

    def test_scope_switch_hold_and_linked_copy_prevent_assignment(self):
        self.setup_build()
        allow(self.root)
        self.assertEqual('use_standing', self.check())
        linked = self.f.base/'linked'
        self.f.git('worktree','add','-qb','linked',str(linked))
        v.install(str(linked), 'main-1', 'worker-1', 'local')
        self.assertEqual('reconcile_current', w.dispatch_check(str(linked), 'main-1', 'task1')['next'])
        with self.assertRaises(v.Conflict):
            w.mutate(str(linked), 'main-1', self.version,
                     dict(action='assign', task_id='task1', packet_id='x', worktree=str(linked)))
        for mode, scope in [('build','Different request'), ('plan',None), ('off',None)]:
            v.set_session(self.root, 'main-1', mode, scope)
            self.assertNotEqual('use_standing', self.check())
            v.set_session(self.root, 'main-1', 'build', 'Compare fixture')
            self.assertEqual('reconcile_current', self.check())
            with self.assertRaisesRegex(v.Conflict, 'reconcile_current'):
                self.assign()
            self.assertNotIn('persistent', select(self.root))
        self.assertEqual('use_standing', self.check())

    def test_compaction_and_pending_delivery_across_steering(self):
        self.setup_build()
        allow(self.root)
        self.assign()
        self.assertEqual(self.check(), 'reconcile_packet')
        self.assertEqual(self.check('wrong'), 'reconcile_packet')
        self.assertEqual(self.check('a'), 'use_standing')
        self.op('packet_state', packet_id='a', state='uncertain')
        self.assertEqual(self.check('a'), 'reconcile_packet')
        self.op('packet_state', packet_id='a', state='running', evidence=['Delivery verified'])
        for source in ('startup','compact','resume'):
            event = dict(session_id='main-1', cwd=self.root, hook_event_name='SessionStart', source=source)
            context = recovery.hook(event)['hookSpecificOutput']['additionalContext'][:4000]
            self.assertIn('All rows match',context)
            self.assertIn('check_existing_worker',context)
        self.assertIn('check_existing_worker', self.hook('What does a row mean?')[:2000])
        worker = recovery.context(self.root,'worker-1')
        self.assertNotIn('Hold new work', worker)
        self.assertNotIn('All rows match', worker)
        v.set_session(self.root, 'main-1', 'build', 'Replacement')
        self.assertEqual('reconcile_current', self.check('a'))
        self.assertIn('Hold new work', recovery.context(self.root, 'worker-1'))
        self.assertEqual('reconcile_current', recovery.resume_next(self.root,'main-1')['action'])
        self.assertEqual(w.read(self.root,'main-1')['tasks']['task1']['packet']['state'], 'running')
        with self.assertRaises(v.Conflict):
            self.assign()

    def test_repairs_are_explicit_and_stop_after_two_failures(self):
        self.setup_build()
        allow(self.root)
        select(self.root, failed_repair='First mismatch')
        select(self.root, progress='Previous mismatch resolved')
        select(self.root, failed_repair='Second finding')
        select(self.root)
        self.assertEqual('use_standing', self.check())
        select(self.root, failed_repair='Same finding remains')
        select(self.root, stop_when='Reworded stop condition')
        self.assertEqual('stop_repair_limit', recovery.resume_next(self.root,'main-1')['action'])
        with self.assertRaises(v.Conflict):
            select(self.root, progress='Reset without direction')
        with self.assertRaises(v.Conflict):
            self.assign()
        self.assertEqual('reconcile_current', self.check())

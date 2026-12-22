import json
import tempfile
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_vibestack
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'))
import vibestack as v
import workflow as w
import scratch
from scratch_store import Store
from pilot_fixture import allow, select


class ScratchLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_vibestack.VibestackTests()
        self.fixture.setUp()
        self.root = str(self.fixture.repo)
        v.install(self.root, 'main-1', 'worker-1', 'local')
        v.set_session(self.root, 'main-1', 'build', 'Current user request')
        self.temp = tempfile.TemporaryDirectory()
        self.store_root = Path(self.temp.name).resolve() / 'scratch'
        Store(self.store_root).init_root()
        self.common = v.identify(self.root)[1]
        self.settings = {'version': 1, 'root': str(self.store_root), 'projects': {str(self.common): ['main-1']}}
        self.settings_patch = patch.object(scratch, 'read_settings', return_value=self.settings)
        self.settings_patch.start()
        self.version = 0
        self.update('add', objective='Requested fix', authority='Current user request')
        allow(self.root)
        select(self.root)

    def tearDown(self):
        self.settings_patch.stop()
        self.temp.cleanup()
        self.fixture.tearDown()

    def update(self, action, **fields):
        ledger = w.mutate(self.root, 'main-1', self.version, {'action': action, 'task_id': 'task1', **fields})
        self.version = ledger['version']
        return ledger

    def state(self):
        path = self.store_root / 'state' / scratch.namespace(self.common, 'main-1') / 'task1.json'
        return json.loads(path.read_text())

    def complete_fields(self):
        self.update('route', route='main_tiny', targets=1, reason='A bounded fix')
        self.update('document', document_id='docs', state='not_needed', evidence=['No reader impact'], next_action='None')

    def finish(self):
        self.update('state', state='done', evidence=['Fixture result inspected'], outcome_check={
            'surface': 'Requested fix', 'readback': {'surface': 'Requested fix', 'source': 'Main fixture view'}, 'basis': 'direct', 'coverage': 'full', 'verdict': 'yes',
            'observed': 'The fixture result contains the requested fix'})

    def confirm(self):
        self.update('scratch_confirm', outputs_durable=True, no_dependent_worker=True,
                    no_pending_publication=True, evidence=['Outputs and obligations checked'])

    def test_substantial_route_prepares_and_verified_close_schedules(self):
        result = self.update('route', route='main_decision', reason='Resolve the final choice',
                             why_no_batch='Single operator decision')
        path = Path(result['scratch_path'])
        self.assertTrue(path.is_dir())
        (path/'sample.tmp').write_text('scratch')
        self.assertEqual(scratch.access(self.root, 'main-1', 'task1', 'run',
                         [sys.executable, '-B', '-c', 'import tempfile,pathlib; assert pathlib.Path(tempfile.gettempdir()).resolve()==pathlib.Path.cwd()/"temporary"']), 0)
        outside = self.fixture.repo / 'probe-output.tmp'
        outside.write_text('review only')
        self.update('document', document_id='docs', state='not_needed', evidence=['No impact'], next_action='None')
        with Store(self.store_root).lease(scratch.namespace(self.common, 'main-1'), 'task1'):
            with self.assertRaises(BlockingIOError):
                self.update('state', state='done', outputs_durable=True, evidence=['Cached result'])
        self.update('state', state='done', outputs_durable=True, evidence=['Accepted result saved'],
                    outcome_check={'surface':'Requested fix', 'readback': {'surface': 'Requested fix', 'source': 'Main fixture view'}, 'basis':'direct', 'coverage':'full',
                                   'verdict':'yes', 'observed':'Requested fix verified'})
        self.assertIsNotNone(self.state()['closed_at'])
        report = w.pre_report(self.root, 'main-1', 'task1', 'done')
        self.assertIn(str(outside.resolve()), report['outside_review_only'])
        self.assertTrue(outside.exists())

    def test_session_automatically_cleans_cache_and_can_verify_saved_reports(self):
        result = self.update('route', route='main_decision', reason='Review results',
                             why_no_batch='Final verification')
        root = Path(result['scratch_path'])
        code = ('import os,pathlib; p=lambda k:pathlib.Path(os.environ[k]); '
                '(p("VIBESTACK_MODULE_CACHE")/"Test.pcm").write_bytes(b"CPCHtest"); '
                '(p("VIBESTACK_TEMP")/"debug.log").write_text("ok"); '
                '(p("VIBESTACK_COPIES")/"summary.pdf").write_text("durable")')
        self.assertEqual(scratch.access(self.root,'main-1','task1','run',[sys.executable,'-B','-c',code]),0)
        self.assertTrue((root/'compiler-cache/Test.pcm').exists())
        with self.assertRaises(v.Conflict):
            scratch.verify_copies(self.root,'main-1','task1',self.root)
        self.update('document', document_id='docs', state='not_needed', evidence=['No impact'],next_action='None')
        ledger=self.update('state',state='done',outputs_durable=True,evidence=['Outputs saved'],
                           outcome_check={'surface':'Requested fix', 'readback': {'surface': 'Requested fix', 'source': 'Main fixture view'},'basis':'direct','coverage':'full',
                                          'verdict':'yes','observed':'Verified'})
        self.assertEqual(ledger['scratch_cleanup']['deleted_files'],1)
        self.assertFalse((root/'compiler-cache/Test.pcm').exists())
        self.assertTrue((root/'temporary/debug.log').exists())
        self.assertTrue((root/'copies/summary.pdf').exists())
        saved=Path(self.root).resolve()/'summary.pdf'
        saved.write_text('durable')
        with self.assertRaises(v.Conflict):
            scratch.verify_copies(self.root,'worker-1','task1',saved.parent)
        self.assertEqual(scratch.verify_copies(self.root,'main-1','task1',saved.parent)['verified'],1)

    def test_idle_review_cannot_cancel_a_task_or_expire_its_payload(self):
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        with patch('scratch.time.time', return_value=4000000000):
            result = scratch.review(self.root, 'main-1', 'task1')
        self.assertEqual(result['tasks'][0]['next'], 'review_inactive')
        self.assertIsNone(self.state()['closed_at'])
        self.assertEqual(w.read(self.root, 'main-1')['tasks']['task1']['state'], 'open')

    def test_done_then_confirm_and_reopen_disarms(self):
        path = Path(scratch.access(self.root, 'main-1', 'task1', 'allocate')['path'])
        (path / 'temp.txt').write_text('temporary')
        self.complete_fields()
        with self.assertRaisesRegex(v.Conflict, 'Choose'):
            self.finish()
        self.assertIsNone(self.state()['closed_at'])
        self.confirm()
        self.finish()
        self.assertIsNotNone(self.state()['closed_at'])
        self.update('state', state='open', evidence=['New authorized work'])
        self.assertIsNone(self.state()['closed_at'])
        self.assertNotIn('scratch_confirmation', w.read(self.root, 'main-1')['tasks']['task1'])

    def test_confirm_before_done_and_new_obligation_disarms(self):
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        self.complete_fields()
        self.confirm()
        self.finish()
        self.assertIsNotNone(self.state()['closed_at'])
        self.update('document', document_id='new-doc', state='needed', evidence=['New documentation impact'], next_action='Draft')
        self.assertIsNone(self.state()['closed_at'])
        with self.assertRaises(v.Conflict): self.confirm()

    def test_cancel_requires_retention_and_preserves_holds(self):
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        with self.assertRaisesRegex(v.Conflict, 'Choose'):
            self.update('state', state='cancelled', evidence=['User cancelled'])
        scratch.access(self.root, 'main-1', 'task1', 'keep')
        self.update('state', state='cancelled', evidence=['User cancelled; retain work product'])
        self.assertTrue(self.state()['kept'])
        scratch.access(self.root, 'main-1', 'task1', 'release')
        self.confirm()
        self.assertIsNotNone(self.state()['closed_at'])
        deadline = self.state()['closed_at']
        self.confirm()
        self.assertEqual(deadline, self.state()['closed_at'])
        self.update('state', state='open', evidence=['User resumed'])
        self.assertIsNone(self.state()['closed_at'])

    def test_cancelled_worker_stays_visible_until_verified_stop(self):
        import recovery
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        self.update('route', route='executor',benefit='shared_state',evidence=['Prior fixture run in paired chat'], reason='Verify the fixture')
        v.set_executor(self.root, 'test-model', 'high')
        self.update('assign', packet_id='job', worktree=self.root)
        self.update('packet_state', packet_id='job', state='running', evidence=['Native dispatch'])
        scratch.access(self.root, 'main-1', 'task1', 'keep')
        self.update('state', state='cancelled', evidence=['User stopped job'])
        self.assertEqual(w.summary(self.root, 'main-1')['pending_count'], 1)
        self.assertIn('"task_state": "cancelled"', recovery.context(self.root, 'worker-1'))
        self.assertTrue(w.pre_report(self.root, 'main-1', 'task1')['outstanding'])
        with self.assertRaises(v.Conflict): self.confirm()
        receipt = dict(packet_id='job', thread_id='worker-1', worktree=str(Path(self.root).resolve()),
                       review='Main verified stopped worker and saved partial outputs', evidence=['Native stop receipt'])
        with self.assertRaises(v.Conflict):
            self.update('settle_cancelled_packet', disposition='never_sent', **receipt)
        self.update('settle_cancelled_packet', disposition='stopped', **receipt)
        self.assertFalse(w.pre_report(self.root, 'main-1', 'task1')['outstanding'])
        self.assertEqual(recovery.context(self.root, 'worker-1'), '')
        self.assertTrue(self.state()['kept'])

    def test_legacy_is_not_allocated_by_updates(self):
        self.complete_fields()
        self.finish()
        self.confirm()
        self.assertEqual([], list((self.store_root / 'tasks').iterdir()))

    def test_executor_only_assigned_packet_and_main_scope(self):
        with self.assertRaises(v.Conflict): scratch.access(self.root, 'worker-1', 'task1', 'run', ['true'])
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        self.update('route', route='executor',benefit='shared_state',evidence=['Prior fixture run in paired chat'], reason='Bounded execution')
        v.set_executor(self.root, 'gpt-6.1-terra', 'ultra')
        self.update('assign', packet_id='packet1', worktree=self.root)
        with self.assertRaises(v.Conflict): scratch.access(self.root, 'worker-1', 'task1', 'run', ['true'])
        self.update('packet_state', packet_id='packet1', state='uncertain')
        with self.assertRaises(v.Conflict): scratch.access(self.root, 'worker-1', 'task1', 'run', ['true'])
        self.update('packet_state', packet_id='packet1', state='sent', evidence=['Native delivery receipt'])
        self.assertEqual(0, scratch.access(self.root, 'worker-1', 'task1', 'run', ['true']))
        v.set_session(self.root, 'main-1', 'plan', None)
        with self.assertRaises(v.Conflict): scratch.access(self.root, 'worker-1', 'task1', 'run', ['true'])
        v.set_session(self.root, 'main-1', 'build', 'Current user request')
        with self.assertRaises(v.Conflict): scratch.access(self.root, 'worker-1', 'task1', 'allocate')
        v.set_session(self.root, 'main-1', 'plan', None)
        with self.assertRaises(v.Conflict): scratch.access(self.root, 'main-1', 'task1', 'allocate')

    def test_keep_survives_reopen_and_requires_explicit_release(self):
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        scratch.access(self.root, 'main-1', 'task1', 'keep')
        self.complete_fields(); self.confirm()
        self.finish()
        self.assertTrue(self.state()['kept'])
        self.update('state', state='open', evidence=['Continued'])
        self.assertTrue(self.state()['kept'])
        scratch.access(self.root, 'main-1', 'task1', 'release')
        self.assertFalse(self.state()['kept'])
        self.assertIsNone(self.state()['closed_at'])

    def test_live_command_lease_blocks_confirmation_without_ledger_change(self):
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        self.complete_fields()
        with Store(self.store_root).lease(scratch.namespace(self.common, 'main-1'), 'task1'):
            with self.assertRaises(BlockingIOError): self.confirm()
        self.assertNotIn('scratch_confirmation', w.read(self.root, 'main-1')['tasks']['task1'])
        self.confirm()

    def test_repeated_confirm_does_not_extend_retention(self):
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        self.complete_fields(); self.confirm()
        self.finish()
        first_closed_at = self.state()['closed_at']
        self.confirm()
        self.assertEqual(first_closed_at, self.state()['closed_at'])

    def test_open_task_allows_updates_and_concurrent_supervised_runs(self):
        first = scratch.access(self.root, 'main-1', 'task1', 'allocate')['path']
        with Store(self.store_root).lease(scratch.namespace(self.common, 'main-1'), 'task1'):
            self.update('route', route='main_tiny', targets=1, reason='Bounded current work')
            self.assertEqual(first, scratch.access(self.root, 'main-1', 'task1', 'allocate')['path'])
            self.assertEqual(0, scratch.access(self.root, 'main-1', 'task1', 'run', ['true']))
            with self.assertRaises(BlockingIOError): self.confirm()
        self.assertIsNone(self.state()['closed_at'])

    def test_missing_settings_keeps_old_workflow_usable(self):
        with patch.object(scratch, 'read_settings', side_effect=FileNotFoundError):
            self.update('route', route='main_tiny', targets=1, reason='Legacy task')
            self.update('document', document_id='docs', state='not_needed', evidence=['No impact'], next_action='None')
            self.finish()
            self.confirm()

    def test_namespaces_are_bound_to_both_common_and_main(self):
        self.assertNotEqual(scratch.namespace(self.common, 'main-1'), scratch.namespace(self.common, 'main-2'))
        self.assertNotEqual(scratch.namespace(self.common, 'main-1'), scratch.namespace(self.common / 'other', 'main-1'))

    def test_completed_retention_release_requires_new_confirmation(self):
        scratch.access(self.root, 'main-1', 'task1', 'allocate')
        self.complete_fields(); self.confirm()
        self.finish()
        scratch.access(self.root, 'main-1', 'task1', 'keep')
        scratch.access(self.root, 'main-1', 'task1', 'release')
        self.assertNotIn('scratch_confirmation', w.read(self.root, 'main-1')['tasks']['task1'])
        self.assertIsNone(self.state()['closed_at'])
        self.version = w.read(self.root, 'main-1')['version']
        self.confirm()
        self.assertIsNotNone(self.state()['closed_at'])

    def test_valid_dotted_task_id_is_supported(self):
        row = w.mutate(self.root, 'main-1', self.version, {'action':'add', 'task_id':'task.v1', 'objective':'Scoped change', 'authority':'User request'})
        path = scratch.access(self.root, 'main-1', 'task.v1', 'allocate')['path']
        self.assertTrue(Path(path).is_dir())
        w.mutate(self.root, 'main-1', row['version'], {'action':'state', 'task_id':'task.v1', 'state':'open', 'evidence':['continuing']})

    def test_unenrolled_cannot_allocate(self):
        self.settings['projects'] = {}
        with self.assertRaises(v.Conflict): scratch.access(self.root, 'main-1', 'task1', 'allocate')
        self.assertEqual([], list((self.store_root / 'tasks').iterdir()))


if __name__ == '__main__': unittest.main()

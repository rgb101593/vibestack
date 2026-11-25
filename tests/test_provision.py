"""Executor lifecycle records in temporary Git repositories; no native chats."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_vibestack

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts/provision.py'


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.f = test_vibestack.VibestackTests()
        self.f.setUp()
        self.repo = self.f.repo
        self.call = self.f.call
        self.call('install', '--main-thread', 'main-1')

    def tearDown(self):
        self.f.tearDown()

    def run_setup(self, command, *args, project=None, session='main-1', okay=True):
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), command, '--project', str(project or self.repo),
                            '--session', session, *args], capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, okay, p.stdout + p.stderr)
        return json.loads(p.stdout if p.returncode == 0 else p.stderr)

    def build(self):
        self.call('executor', '--model', 'gpt-6.1-terra', '--thinking', 'ultra')
        self.call('session', '--session', 'main-1', '--mode', 'build', '--scope', 'Approved synthetic task')

    def prepare(self, **kw):
        return self.run_setup('prepare', '--authority', 'User requested a new executor with selected settings', **kw)

    def observe(self, attempt, receipt, **kw):
        p = self.f.base / 'observation.json'
        p.write_text(json.dumps(receipt))
        return self.run_setup('observe', '--attempt', attempt, '--input', str(p), **kw)

    def ready(self, **kw):
        return {'thread_id': 'executor-created', 'host': 'local', 'cwd': str(self.repo),
                'evidence': 'Synthetic native identity readback', **kw}

    def test_unpaired_enrollment_is_off_and_requires_selection(self):
        s = self.call('status', '--session', 'main-1')
        self.assertTrue(s['installed'])
        self.assertEqual(s['pairing_state'], 'executor_required')
        self.assertIsNone(s['pair']['executor_thread'])
        self.assertEqual(s['executor']['state'], 'selection_required')
        self.assertEqual(s['session']['mode'], 'off')
        self.assertFalse((self.f.common / 'vibestack/executor-setup.json').exists())
        self.call('install', '--main-thread', 'main-1')

    def test_off_plan_unselected_and_foreign_main_cannot_prepare(self):
        self.prepare(okay=False)
        self.call('session', '--session', 'main-1', '--mode', 'plan')
        self.prepare(okay=False)
        self.call('session', '--session', 'main-1', '--mode', 'build', '--scope', 'Test')
        self.prepare(okay=False)
        self.build()
        self.prepare(session='another-main', okay=False)
        self.assertTrue(self.prepare()['create_allowed'])

    def test_concurrent_preparation_grants_one_creation_only(self):
        self.build()
        cmd = [sys.executable, '-B', str(SCRIPT), 'prepare', '--project', str(self.repo), '--session', 'main-1', '--authority', 'Explicit user request']
        procs = [subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        results = []
        for p in procs:
            out, err = p.communicate(timeout=15); self.assertEqual(p.returncode, 0, err); results.append(json.loads(out))
        self.assertEqual(sorted(r['action'] for r in results), ['create', 'reconcile'])
        self.assertEqual(len({r['attempt']['attempt_id'] for r in results}), 1)

    def test_linked_resume_and_model_change_preserve_pending_attempt(self):
        self.build(); first = self.prepare()
        second = self.f.second(); self.call('install', '--main-thread', 'main-1', project=second)
        self.call('executor', '--model', 'gpt-6.1-sol', '--thinking', 'high')
        resumed = self.prepare(project=second)
        self.assertEqual(resumed['action'], 'reconcile')
        self.assertEqual(resumed['attempt'], first['attempt'])
        self.assertEqual(resumed['attempt']['choice']['model'], 'gpt-6.1-terra')

    def test_queued_id_is_saved_without_binding_or_duplicate_creation(self):
        self.build(); a = self.prepare()['attempt']['attempt_id']
        r = self.observe(a, {'client_thread_id': 'queued-1', 'evidence': 'Synthetic queued response'})
        self.assertEqual(r['action'], 'reconcile')
        self.assertIsNone(self.call('status')['pair']['executor_thread'])
        self.assertFalse(self.prepare()['create_allowed'])
        self.observe(a, {'client_thread_id': 'different', 'evidence': 'Different queue'}, okay=False)

    def test_verified_binding_is_idempotent_and_reinstallation_reuses_it(self):
        self.build(); a = self.prepare()['attempt']['attempt_id']
        self.assertEqual(self.observe(a, self.ready())['action'], 'bound')
        self.assertEqual(self.observe(a, self.ready())['action'], 'bound')
        self.call('install', '--main-thread', 'main-1')
        self.assertEqual(self.call('status')['pairing_state'], 'ready')
        self.assertEqual(self.prepare()['action'], 'reuse')
        self.observe(a, self.ready(thread_id='replacement'), okay=False)

    def test_wrong_host_main_worktree_or_attempt_does_not_bind(self):
        self.build(); a = self.prepare()['attempt']['attempt_id']
        self.observe('stale-attempt', self.ready(), okay=False)
        self.observe(a, self.ready(host='other-host'), okay=False)
        self.observe(a, self.ready(thread_id='main-1'), okay=False)
        self.observe(a, self.ready(cwd=str(self.f.second())), okay=False)
        self.observe(a, self.ready(), session='other-main', okay=False)
        self.assertIsNone(self.call('status')['pair']['executor_thread'])

    def test_off_can_record_known_result_without_reauthorizing_dispatch(self):
        self.build(); a = self.prepare()['attempt']['attempt_id']
        self.call('session', '--session', 'main-1', '--mode', 'off')
        r = self.observe(a, self.ready())
        self.assertFalse(r['dispatch_allowed'])
        self.assertEqual(self.call('status', '--session', 'main-1')['session']['mode'], 'off')

    def test_partial_binding_preserves_known_identity_for_reconciliation(self):
        self.build(); a = self.prepare()['attempt']['attempt_id']
        sys.path.insert(0, str(SCRIPT.parent))
        try:
            spec = importlib.util.spec_from_file_location('provision_trial', SCRIPT)
            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            original = m.v.atomic_write
            def interrupted(path, data, *args, **kw):
                if path.name == 'pair.json': raise OSError('Injected interruption')
                return original(path, data, *args, **kw)
            with patch.object(m.v, 'atomic_write', side_effect=interrupted):
                with self.assertRaises(OSError): m.observe(str(self.repo), 'main-1', a, self.ready())
        finally:
            sys.path.pop(0)
        self.assertEqual(self.prepare()['action'], 'reconcile')
        self.observe(a, self.ready(thread_id='replacement'), okay=False)
        self.assertEqual(self.observe(a, self.ready())['action'], 'bound')

    def test_removal_preserves_pending_creation_and_choice(self):
        self.build(); self.prepare()
        path = self.f.common / 'vibestack/executor-setup.json'; before = path.read_bytes()
        self.call('uninstall'); self.call('install', '--main-thread', 'main-1')
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.prepare()['action'], 'reconcile')


if __name__ == '__main__':
    unittest.main()

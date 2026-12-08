"""Recovery boundaries exercised against real temporary Git repositories."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'
sys.path.insert(0, str(SCRIPTS))
import recovery as r
import vibestack as v


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve() / 'repo with spaces'
        self.root.mkdir()
        for args in [('init', '-q'), ('config', 'user.name', 'Fixture'), ('config', 'user.email', 'fixture@example.test')]:
            self.git(*args)
        (self.root / 'file.txt').write_text('original\n')
        self.git('add', 'file.txt'); self.git('commit', '-qm', 'fixture')
        v.install(str(self.root), 'main', 'worker', 'local')
        v.set_session(str(self.root), 'main', 'build', 'Fix the heading', 'errand')
        self.task = {'task_id': 'heading-1', 'objective': 'Fix the heading', 'phase': 'in_progress',
                     'completed': [], 'next_action': 'Inspect file.txt', 'evidence': [], 'executor': None}

    def tearDown(self): self.temp.cleanup()

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], stderr=subprocess.DEVNULL, text=True).strip()

    def save(self, version=0, **changes):
        return r.save(str(self.root), 'main', {**self.task, **changes}, version)

    def test_real_hook_process_returns_pending_closeout_without_writes(self):
        cp = self.save(phase='ready_to_report', completed=['Heading fixed'], evidence=['file.txt:1'], next_action='Report the result')
        v.set_session(str(self.root), 'main', 'plan', None)
        session = self.root / '.git/vibestack/sessions/main.json'
        before = session.read_bytes()
        payload = {'hook_event_name': 'SessionStart', 'source': 'compact', 'cwd': str(self.root), 'session_id': 'main'}
        proc = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'recovery.py'), 'hook'], input=json.dumps(payload), capture_output=True, text=True, check=True)
        out = json.loads(proc.stdout)['hookSpecificOutput']['additionalContext']
        self.assertIn('final report is pending', out)
        self.assertIn('heading-1', out)
        self.assertIn('unified', out)
        self.assertEqual(session.read_bytes(), before)
        self.assertEqual((self.root / 'file.txt').read_text(), 'original\n')

    def test_new_chat_and_off_never_restore_old_work(self):
        self.save()
        self.assertEqual(r.context(str(self.root), 'other'), '')
        v.set_session(str(self.root), 'main', 'off', None)
        self.assertEqual(r.context(str(self.root), 'main'), '')
        v.set_session(str(self.root), 'main', 'plan', None)
        self.assertNotIn('heading-1', r.context(str(self.root), 'main'))
        self.assertEqual(v.status(str(self.root), 'main')['session']['work_style'], 'unified')

    def test_checkpoint_compare_and_swap_and_new_task_boundary(self):
        self.save()
        with self.assertRaises(v.Conflict): self.save()
        with self.assertRaises(v.Conflict): self.save(1, task_id='other')
        cp = r.save(str(self.root), 'main', {**self.task, 'task_id': 'new'}, 1, replace_task=True)
        self.assertEqual(cp['version'], 2)

    def test_waiting_assignment_identity_and_newer_scope(self):
        with self.assertRaises(v.Conflict): self.save(phase='waiting_executor')
        self.save(phase='waiting_executor', executor={'packet_id': 'p1', 'thread_id': 'worker', 'status': 'uncertain'})
        v.set_session(str(self.root), 'main', 'build', 'New user correction', 'project')
        value = r.context(str(self.root), 'main')
        self.assertIn('scope changed', value)
        self.assertIn('New user correction', value)
        self.assertIn('not permission to resend', value)

    def test_new_scope_suppresses_older_closeout_directive(self):
        self.save(phase='ready_to_report', evidence=['file.txt'], next_action='Report')
        v.set_session(str(self.root), 'main', 'plan', 'Investigate the new request')
        context = r.context(str(self.root), 'main')
        self.assertIn('Investigate the new request', context)
        self.assertNotIn('close out this task', context)

    def test_shared_ignore_survives_first_hook_removal(self):
        other = self.root.parent / 'linked'
        self.git('worktree', 'add', '-qb', 'linked', str(other))
        v.install(str(other), 'main', 'worker', 'local')
        exclude = self.root / '.git/info/exclude'; before = exclude.read_bytes()
        r.configure(str(self.root), 'install'); r.configure(str(other), 'install')
        r.configure(str(self.root), 'remove')
        self.assertTrue(r.configure(str(other), 'status')['configured'])
        out = subprocess.check_output(['git', '-C', str(other), 'status', '--porcelain'], text=True)
        self.assertNotIn('.codex/', out)
        r.configure(str(other), 'remove')
        self.assertEqual(exclude.read_bytes(), before)

    def test_linked_worktree_points_to_original_assignment(self):
        self.save()
        other = self.root.parent / 'other'
        self.git('worktree', 'add', '-qb', 'other', str(other))
        v.install(str(other), 'main', 'worker', 'local')
        self.assertIn('saved working copy differs', r.context(str(other), 'main'))

    def test_invalid_or_oversized_checkpoints_do_not_replace_progress(self):
        self.save()
        before = v.session_path(self.root / '.git', 'main').read_bytes()
        for change in ({'phase': 'complete'}, {'objective': 'x'*2001}, {'evidence': ['x']*13}, {'task_id': '../escape'}):
            with self.assertRaises(v.Conflict): self.save(1, **change)
        self.assertEqual(v.session_path(self.root / '.git', 'main').read_bytes(), before)

    def test_install_remove_preserve_other_hooks_and_never_trust_them(self):
        path = self.root / '.codex/hooks.json';path.parent.mkdir()
        foreign = {'matcher': 'startup', 'hooks': [{'type': 'command', 'command': 'echo unrelated'}]}
        original = {'description': 'User hooks', 'hooks': {'SessionStart': [foreign], 'Stop': []}}
        path.write_text(json.dumps(original))
        exclude = self.root / '.git/info/exclude';before = exclude.read_bytes()
        state = v.session_path(self.root / '.git', 'main').read_bytes()
        r.configure(str(self.root), 'install')
        r.configure(str(self.root), 'install')
        self.assertTrue(r.configure(str(self.root), 'status')['configured'])
        self.assertEqual(len(json.loads(path.read_text())['hooks']['SessionStart']), 2)
        with self.assertRaises(v.Conflict): v.uninstall(str(self.root))
        r.configure(str(self.root), 'remove')
        self.assertEqual(json.loads(path.read_text()), original)
        self.assertEqual(exclude.read_bytes(), before)
        self.assertEqual(v.session_path(self.root / '.git', 'main').read_bytes(), state)

    def test_hook_ownership_conflict_and_symlink_refuse(self):
        r.configure(str(self.root), 'install')
        path = self.root / '.codex/hooks.json';data=json.loads(path.read_text())
        data['hooks']['SessionStart'][0]['matcher']='resume';path.write_text(json.dumps(data))
        before = path.read_bytes()
        with self.assertRaises(v.Conflict): r.configure(str(self.root), 'remove')
        self.assertEqual(path.read_bytes(), before)

    def test_irrelevant_hook_events_are_noops(self):
        self.assertEqual(r.hook({'hook_event_name':'SubagentStart'}), {})
        self.assertEqual(r.hook({'hook_event_name':'SessionStart','source':'fork'}), {})


if __name__ == '__main__': unittest.main()

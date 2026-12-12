"""Real temporary Git repositories; no installed user skills or provider calls."""
import importlib.util
import json
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


HELPER = Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts/vibestack.py'


class VibestackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.test')
        (self.repo / 'tracked.txt').write_text('baseline\n')
        self.git('add', 'tracked.txt')
        self.git('commit', '-qm', 'initial')
        self.skill = self.base / 'package'
        (self.skill / 'scripts').mkdir(parents=True)
        (self.skill / 'agents').mkdir()
        shutil.copyfile(HELPER, self.skill / 'scripts/vibestack.py')
        (self.skill / 'SKILL.md').write_text('Synthetic fixture\n')
        (self.skill / 'agents/openai.yaml').write_text('interface: {}\n')
        self.helper = self.skill / 'scripts/vibestack.py'
        self.common = self.repo / '.git'

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], stderr=subprocess.STDOUT, text=True).strip()

    def call(self, command, *args, project=None, okay=True):
        proc = subprocess.run([sys.executable, str(self.helper), command, '--project', str(project or self.repo), *args],
                              capture_output=True, text=True)
        if okay and proc.returncode:
            self.fail(f'{command} failed: {proc.stderr}')
        if not okay and proc.returncode == 0:
            self.fail(f'{command} unexpectedly passed')
        return json.loads(proc.stdout if proc.returncode == 0 else proc.stderr)

    def install(self, project=None, main='main-1', executor='exec-1', okay=True):
        return self.call('install', '--main-thread', main, '--executor-thread', executor, project=project, okay=okay)

    def second(self):
        path = self.base / 'linked'
        self.git('worktree', 'add', '-qb', 'linked-branch', str(path))
        return path

    def state_paths(self, root=None):
        root = root or self.repo
        return root / 'AGENTS.md', root / '.agents/skills/vibeon', self.common / 'info/exclude'

    def test_install_idempotence_pair_and_byte_preservation(self):
        agents, link, exclude = self.state_paths()
        agents.write_bytes(b'original without newline')
        original_exclude = exclude.read_bytes()
        first = self.install()
        self.assertEqual(first['result'], 'installed')
        self.assertEqual(first['documentation']['state'], 'unresolved')
        self.assertEqual(self.install()['result'], 'already_installed')
        self.install(main='other', okay=False)
        self.assertTrue(link.is_symlink())
        agents.write_bytes(agents.read_bytes() + b'User later addition\n')
        self.call('uninstall')
        self.assertEqual(agents.read_bytes(), b'original without newline\nUser later addition\n')
        self.assertEqual(exclude.read_bytes(), original_exclude)
        self.assertFalse(os.path.lexists(link))
        self.assertEqual(self.call('status')['pair']['main_thread'], 'main-1')

    def test_uninstall_exactly_restores_original_without_newline_when_no_user_suffix(self):
        agents, _, _ = self.state_paths()
        agents.write_bytes(b'original without newline')
        self.install()
        self.call('uninstall')
        self.assertEqual(agents.read_bytes(), b'original without newline')

    def test_two_worktrees_keep_shared_exclude_until_last(self):
        second = self.second()
        self.install()
        self.install(project=second)
        exclude = self.common / 'info/exclude'
        self.call('uninstall', project=second)
        self.assertIn(b'/.agents/skills/vibeon', exclude.read_bytes())
        self.call('uninstall')
        self.assertNotIn(b'/.agents/skills/vibeon', exclude.read_bytes())

    def test_installed_snapshot_helper_can_install_another_worktree(self):
        second = self.second()
        first = self.install()
        installed = self.repo / '.agents/skills/vibeon/scripts/vibestack.py'
        proc = subprocess.run([sys.executable, str(installed), 'install', '--project', str(second),
                               '--main-thread', 'main-1', '--executor-thread', 'exec-1'],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)['digest'], first['digest'])

    def test_modified_block_refuses_without_partial_removal(self):
        self.install()
        agents, link, exclude = self.state_paths()
        agents.write_bytes(agents.read_bytes().replace(b'OFF by default', b'ON by default'))
        before = (agents.read_bytes(), os.readlink(link), exclude.read_bytes())
        self.call('uninstall', okay=False)
        self.assertEqual(before, (agents.read_bytes(), os.readlink(link), exclude.read_bytes()))

    def test_modified_link_refuses_without_partial_removal(self):
        self.install()
        agents, link, exclude = self.state_paths()
        link.unlink()
        link.symlink_to(self.base / 'elsewhere')
        before = (agents.read_bytes(), os.readlink(link), exclude.read_bytes())
        self.call('uninstall', okay=False)
        self.assertEqual(before, (agents.read_bytes(), os.readlink(link), exclude.read_bytes()))

    def test_foreign_skill_refuses_before_any_installation_mutation(self):
        agents, link, exclude = self.state_paths()
        link.mkdir(parents=True)
        (link / 'mine').write_text('preserve')
        original = exclude.read_bytes()
        self.install(okay=False)
        self.assertEqual((link / 'mine').read_text(), 'preserve')
        self.assertFalse(agents.exists())
        self.assertFalse((self.common / 'vibestack').exists())
        self.assertEqual(exclude.read_bytes(), original)

    def test_source_symlink_refused(self):
        (self.skill / 'references').symlink_to(self.base, target_is_directory=True)
        self.install(okay=False)
        self.assertFalse((self.common / 'vibestack').exists())

    def test_sessions_are_separate_off_and_build_is_scoped(self):
        self.install()
        self.assertEqual(self.call('status', '--session', 'one')['session']['mode'], 'off')
        self.call('session', '--session', 'one', '--mode', 'build', okay=False)
        self.call('session', '--session', 'one', '--mode', 'build', '--scope', 'Only tests')
        self.assertEqual(self.call('status', '--session', 'one')['session']['scope'], 'Only tests')
        self.assertEqual(self.call('status', '--session', 'two')['session']['mode'], 'off')
        self.call('session', '--session', '../outside', '--mode', 'plan', okay=False)
        self.call('session', '--session', 'one', '--mode', 'off')
        self.assertIsNone(self.call('status', '--session', 'one')['session']['scope'])
        self.call('session', '--session', 'one', '--mode', 'plan', '--scope', 'Investigation only')
        result = self.call('status', '--session', 'one')
        self.assertEqual(result['session']['scope'], 'Investigation only')
        self.assertFalse(result['grants_authority'])

    def test_shared_mapping_discovery_and_readonly_status(self):
        self.install()
        mapping = self.common / 'company-documentation.json'
        mapping.write_text('{}')
        snapshot = {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in self.common.rglob('*') if p.is_file()}
        result = self.call('status')
        self.assertEqual(result['documentation'], {'state': 'found', 'path': str(mapping.resolve())})
        self.assertEqual(snapshot, {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in self.common.rglob('*') if p.is_file()})

    def test_legacy_session_reads_as_unified_without_rewriting(self):
        self.install()
        folder = self.common / 'vibestack/sessions'
        folder.mkdir()
        path = folder / 'main-1.json'
        original = b'{"session_id":"main-1","mode":"plan","scope":"Existing work","grants_authority":false}\n'
        path.write_bytes(original)
        result = self.call('status', '--session', 'main-1')['session']
        self.assertEqual(result['work_style'], 'unified')
        self.assertEqual(result['scope'], 'Existing work')
        self.assertEqual(path.read_bytes(), original)

    def test_legacy_errand_alias_uses_one_workflow_across_linked_resume(self):
        self.install()
        second = self.second()
        self.install(project=second)
        self.call('executor', '--model', 'test-model-a', '--thinking', 'high')
        choice = (self.common / 'vibestack/executor.json').read_bytes()
        self.call('session', '--session', 'main-1', '--mode', 'plan', '--work-style', 'errand')
        self.call('session', '--session', 'main-1', '--mode', 'build', '--scope', 'One fix', project=second)
        self.assertEqual(self.call('status', '--session', 'main-1')['session']['work_style'], 'unified')
        self.call('session', '--session', 'main-1', '--mode', 'plan')
        resumed = self.call('status', '--session', 'main-1', project=second)['session']
        self.assertEqual(resumed['work_style'], 'unified')
        self.assertIsNone(resumed['scope'])
        self.assertEqual(resumed['mode'], 'plan')
        self.assertFalse(resumed['grants_authority'])
        self.assertEqual(self.call('status', '--session', 'other')['session']['work_style'], 'unified')
        self.assertEqual((self.common / 'vibestack/executor.json').read_bytes(), choice)
        self.assertEqual((self.repo / 'tracked.txt').read_text(), 'baseline\n')

    def test_project_switch_and_off_end_errand_style(self):
        self.install()
        args = ('session', '--session', 'main-1')
        self.call(*args, '--mode', 'plan', '--work-style', 'errand')
        self.call(*args, '--mode', 'plan', '--work-style', 'project')
        self.assertEqual(self.call('status', '--session', 'main-1')['session']['work_style'], 'unified')
        self.call(*args, '--mode', 'build', '--work-style', 'errand', '--scope', 'One fix')
        before = (self.common / 'vibestack/sessions/main-1.json').read_bytes()
        self.call(*args, '--mode', 'build', '--work-style', 'errand', okay=False)
        self.assertEqual((self.common / 'vibestack/sessions/main-1.json').read_bytes(), before)
        self.call(*args, '--mode', 'off', '--work-style', 'errand')
        self.call(*args, '--mode', 'plan')
        state = self.call('status', '--session', 'main-1')['session']
        self.assertEqual(state['work_style'], 'unified')
        self.assertIsNone(state['scope'])

    def test_executor_requires_choice_without_a_silent_default(self):
        self.install()
        result = self.call('status', '--session', 'main-1')
        self.assertEqual(result['executor'], {'state': 'selection_required', 'model': None, 'thinking': None})
        self.assertFalse((self.common / 'vibestack/executor.json').exists())
        self.assertEqual(result['session']['mode'], 'off')

    def test_executor_choice_is_shared_preserved_and_does_not_activate(self):
        self.install()
        second = self.second()
        self.install(project=second)
        pair = (self.common / 'vibestack/pair.json').read_bytes()
        self.call('executor', '--model', 'test-model-a', '--thinking', 'high')
        self.assertEqual(self.call('status', project=second)['executor'],
                         {'state': 'selected', 'model': 'test-model-a', 'thinking': 'high'})
        self.call('uninstall')
        self.install()
        self.assertEqual(self.call('status')['executor']['model'], 'test-model-a')
        self.call('executor', '--model', 'test-model-b', '--thinking', 'medium', project=second)
        self.assertEqual(self.call('status', '--session', 'main-1')['session']['mode'], 'off')
        self.assertEqual(self.call('status')['executor']['model'], 'test-model-b')
        self.assertEqual((self.common / 'vibestack/pair.json').read_bytes(), pair)

    def test_executor_rejects_invalid_values_and_foreign_file(self):
        self.install()
        self.call('executor', '--model', 'test-model-a', '--thinking', 'high')
        path = self.common / 'vibestack/executor.json'
        before = path.read_bytes()
        for value in ('', 'model with spaces', 'model\nextra', 'x' * 129):
            self.call('executor', '--model', value, '--thinking', 'high', okay=False)
            self.assertEqual(path.read_bytes(), before)
        spec = importlib.util.spec_from_file_location('executor_choice_fixture', self.helper)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with self.assertRaises(module.Conflict):
            module.set_executor(str(self.repo), 'test-model-a', 'invalid')
        self.assertEqual(path.read_bytes(), before)
        target = self.base / 'foreign-choice.json'
        target.write_bytes(before)
        path.unlink()
        path.symlink_to(target)
        self.call('executor', '--model', 'test-model-b', '--thinking', 'medium', okay=False)
        self.assertEqual(target.read_bytes(), before)
        self.call('status', okay=False)

    def test_executor_does_not_create_pair_and_damaged_choice_is_not_defaulted(self):
        self.call('executor', '--model', 'test-model-a', '--thinking', 'high', okay=False)
        self.assertFalse((self.common / 'vibestack').exists())
        self.install()
        path = self.common / 'vibestack/executor.json'
        path.write_text('{"model":"test-model-a"}')
        self.call('status', okay=False)
        self.assertEqual(path.read_text(), '{"model":"test-model-a"}')

    def test_record_is_immutable_and_rejects_missing_and_traversal(self):
        digest = self.install()['digest']
        data = {'run_id': 'run-1', 'case_id': 'case-1', 'recorded_at': '2026-11-10T00:00:00Z',
                'candidate': {'vibestack_digest': digest, 'project_revision': self.git('rev-parse', 'HEAD'), 'worktree': str(self.repo)},
                'mode': 'plan', 'expected': 'Plan only', 'observed': 'No writes', 'result': 'pass',
                'evidence': ['test receipt'], 'models': {}, 'metrics': {'tokens': None}, 'follow_up': None}
        path = self.base / 'input.json'
        path.write_text(json.dumps(data))
        result = self.call('record', '--input', str(path))
        initial = Path(result['path']).read_bytes()
        self.call('record', '--input', str(path), okay=False)
        self.assertEqual(Path(result['path']).read_bytes(), initial)
        path.write_text(json.dumps(dict(data, run_id='native', continuation='persistent')))
        saved = self.call('record', '--input', str(path))
        self.assertEqual(json.loads(Path(saved['path']).read_text())['continuation'], 'persistent')
        for update in ({'run_id': 'invalid', 'continuation': 'inferred'}, {'run_id': '../oops'}, {'evidence': []}, {'candidate': {}}, {'recorded_at': '2026-11-10'}, {'recorded_at': 'invalid'}, {'work_style': 'unknown'}):
            bad = dict(data, **update)
            path.write_text(json.dumps(bad))
            self.call('record', '--input', str(path), okay=False)
        path.write_text(json.dumps(dict(data, run_id='nan-test', metrics={'tokens': float('nan')})))
        self.call('record', '--input', str(path), okay=False)
        path.write_text(json.dumps(dict(data, run_id='errand-result', work_style='errand')))
        saved = self.call('record', '--input', str(path))
        self.assertEqual(json.loads(Path(saved['path']).read_text())['work_style'], 'errand')
        self.assertEqual(Path(result['path']).read_bytes(), initial)

    def test_modified_release_refuses_removal_and_reinstall(self):
        self.install()
        agents, link, exclude = self.state_paths()
        (link / 'SKILL.md').write_text('modified')
        before = (agents.read_bytes(), os.readlink(link), exclude.read_bytes())
        self.call('uninstall', okay=False)
        self.install(okay=False)
        self.assertEqual(before, (agents.read_bytes(), os.readlink(link), exclude.read_bytes()))

    def test_concurrent_installs_are_serialized(self):
        args = [sys.executable, str(self.helper), 'install', '--project', str(self.repo), '--main-thread', 'main-1', '--executor-thread', 'exec-1']
        procs = [subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        replies = [p.communicate(timeout=20) for p in procs]
        self.assertEqual([p.returncode for p in procs], [0, 0], replies)
        self.assertEqual({json.loads(o)['result'] for o, _ in replies}, {'installed', 'already_installed'})

    def test_failed_install_restores_existing_files(self):
        agents, link, exclude = self.state_paths()
        agents.write_bytes(b'original\n')
        old_exclude = exclude.read_bytes()
        spec = importlib.util.spec_from_file_location('vibestack_fixture', self.helper)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch.object(module.os, 'symlink', side_effect=OSError('simulated failure')):
            with self.assertRaises(OSError):
                module.install(str(self.repo), 'main-1', 'exec-1', 'local')
        self.assertEqual(agents.read_bytes(), b'original\n')
        self.assertEqual(exclude.read_bytes(), old_exclude)
        self.assertFalse(os.path.lexists(link))
        self.assertFalse((self.common / 'vibestack/pair.json').exists())


    def test_bytecode_caches_do_not_change_release_digest(self):
        first = self.install()
        py_compile.compile(str(self.helper), doraise=True)
        (self.skill / 'stray.pyc').write_bytes(b'ignored')
        (self.skill / 'stray.pyo').write_bytes(b'ignored')
        self.assertEqual(self.install()['digest'], first['digest'])
        installed = self.repo / '.agents/skills/vibeon/scripts/vibestack.py'
        py_compile.compile(str(installed), doraise=True)
        self.assertEqual(self.call('status')['integrity'], 'valid')
        second = self.second()
        proc = subprocess.run([sys.executable, str(installed), 'install', '--project', str(second),
                               '--main-thread', 'main-1', '--executor-thread', 'exec-1'],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)['digest'], first['digest'])

    def test_symlink_inside_cache_is_still_rejected(self):
        cache = self.skill / '__pycache__'
        cache.mkdir()
        (cache / 'foreign.pyc').symlink_to(self.helper)
        self.install(okay=False)
        self.assertFalse((self.common / 'vibestack').exists())

    def test_exclude_without_newline_preserves_original_and_later_pattern(self):
        exclude = self.common / 'info/exclude'
        exclude.write_bytes(b'original-pattern')
        self.install()
        self.call('uninstall')
        self.assertEqual(exclude.read_bytes(), b'original-pattern')
        self.install()
        exclude.write_bytes(exclude.read_bytes() + b'user-pattern\n')
        self.call('uninstall')
        self.assertEqual(exclude.read_bytes(), b'original-pattern\nuser-pattern\n')

    def test_status_reports_absent_valid_and_damaged_without_writes(self):
        before = {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in self.common.rglob('*') if p.is_file()}
        absent = self.call('status')
        self.assertEqual(absent['integrity'], 'not_installed')
        self.assertFalse(absent['installed'])
        self.assertEqual(before, {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in self.common.rglob('*') if p.is_file()})
        self.install()
        self.assertEqual(self.call('status')['integrity'], 'valid')
        agents, link, exclude = self.state_paths()
        original_agents = agents.read_bytes()
        target = os.readlink(link)
        original_skill = (link / 'SKILL.md').read_bytes()
        for kind in ('routing', 'link', 'release'):
            with self.subTest(kind=kind):
                if kind == 'routing':
                    agents.write_bytes(original_agents.replace(b'OFF by default', b'ON by default'))
                elif kind == 'link':
                    link.unlink()
                    link.symlink_to(self.base / 'foreign')
                else:
                    (link / 'SKILL.md').write_text('altered')
                before = (agents.read_bytes(), os.readlink(link), exclude.read_bytes())
                report = self.call('status')
                self.assertEqual(report['integrity'], 'damaged')
                self.assertFalse(report['installed'])
                self.assertEqual(before, (agents.read_bytes(), os.readlink(link), exclude.read_bytes()))
                if kind == 'routing':
                    agents.write_bytes(original_agents)
                elif kind == 'link':
                    link.unlink()
                    link.symlink_to(target)
                else:
                    (link / 'SKILL.md').write_bytes(original_skill)

    def test_status_reports_foreign_unowned_skill(self):
        _, link, _ = self.state_paths()
        link.mkdir(parents=True)
        result = self.call('status')
        self.assertEqual(result['integrity'], 'foreign_or_unowned')
        self.assertFalse(result['installed'])


if __name__ == '__main__':
    unittest.main()

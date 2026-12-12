import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'))
import cleanup_host as host
from scratch_store import Store


class CleanupHostTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.settings = self.base / 'settings.json'

    def test_schedule_sweeps_only_enrolled_namespace_and_replaces_summary(self):
        scratch = self.base / 'scratch'
        store = Store(scratch)
        store.init_root()
        common = '/example/.git'
        allowed = host.namespace_for(common, 'main')
        other = host.namespace_for(common, 'unregistered')
        host.atomic_file(self.settings, host.json_bytes({'version': 1, 'root': str(scratch), 'projects': {common: ['main']}}))
        for ns in (allowed, other):
            path = store.open_task(ns, 'old')
            (path / 'temporary/file.log').write_bytes(b'fixture')
            with patch('scratch_store.time.time', return_value=100):
                store.close(ns, 'old')
        preview = host.sweep(self.settings)
        self.assertEqual(preview['eligible_tasks'], 1)
        self.assertEqual(preview['eligible'][0]['task'], 'old')
        self.assertFalse((self.base / 'last-sweep.json').exists())
        result = host.sweep(self.settings, apply=True)
        self.assertEqual((result['deleted_tasks'], result['deleted_bytes']), (1, 7))
        self.assertTrue((scratch / 'tasks' / other / 'old' / 'temporary/file.log').exists())
        host.sweep(self.settings, apply=True)
        receipt = json.loads((self.base / 'last-sweep.json').read_text())
        self.assertEqual(receipt['deleted_tasks'], 0)
        self.assertEqual(sum(row['deleted_bytes'] for row in receipt['days'].values()), 7)
        self.assertEqual(sum(row['runs'] for row in receipt['days'].values()), 2)

    def test_home_alias_is_resolved_without_following_a_cleanup_directory_link(self):
        alias = self.base / 'alias'
        home = self.base / 'user'
        home.mkdir()
        alias.symlink_to(home, target_is_directory=True)
        env = dict(os.environ, HOME=str(alias), PYTHONPATH=str(Path(host.__file__).parent))
        command = [sys.executable, '-B', '-c',
                   'import cleanup_host as h; import scratch; print(h.BASE); print(scratch.configured_store("/project/.git", "main"))']
        result = subprocess.run(command, env=env, text=True, capture_output=True, check=True)
        configured = home / 'Library/Application Support/Vibestack Cleanup'
        self.assertEqual(result.stdout.splitlines(), [str(configured), 'None'])
        configured.parent.mkdir(parents=True)
        configured.symlink_to(self.base, target_is_directory=True)
        result = subprocess.run(command, env=env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('canonical path', result.stderr)

    def test_config_refuses_symlinks_and_broad_permissions(self):
        target = self.base / 'real'
        target.write_bytes(b'{}')
        self.settings.symlink_to(target)
        with self.assertRaises(OSError):
            host.read_settings(self.settings)
        self.settings.unlink()
        target.rename(self.settings)
        self.settings.chmod(0o644)
        with self.assertRaises(ValueError):
            host.read_settings(self.settings)

    def test_setup_preserves_other_enrollments_and_refuses_old_data(self):
        home = self.base
        (home / 'Library/Application Support').mkdir(parents=True)
        base = home / 'Library/Application Support/Vibestack Cleanup'
        settings = base / 'settings.json'
        running = []
        native_run = subprocess.run

        def run(args, **kwargs):
            if args[0] != 'launchctl':
                return native_run(args, **kwargs)
            if args[1] == 'bootstrap':
                running.append(args[-1])
                return subprocess.CompletedProcess(args, 0)
            stdout = (running[0] + ' ' + str(base / 'current/cleanup_host.py')) if running else ''
            return subprocess.CompletedProcess(args, 0 if running else 1, stdout=stdout)

        with patch.object(host, 'BASE', base), patch.object(host, 'SETTINGS', settings), \
             patch.object(Path, 'home', return_value=home), patch.object(sys, 'platform', 'darwin'), \
             patch.object(Store, '_mountpoints', return_value=set()), patch.object(subprocess, 'run', side_effect=run), \
             patch.object(host, 'enrolled_projects', side_effect=lambda projects: {projects[0]: ['main']}):
            host.install(['/one/.git'])
            host.install(['/two/.git'])
            self.assertEqual(len(running), 1)
            self.assertEqual(set(host.read_settings(settings)['projects']), {'/one/.git', '/two/.git'})
            plist = plistlib.loads(Path(running[0]).read_bytes())
            self.assertEqual(plist['StartCalendarInterval'], {'Hour': 3, 'Minute': 15})
            self.assertEqual(plist['ProgramArguments'][-2:], ['sweep', '--apply'])
            store = Store(base/'scratch')
            store.open_task(host.namespace_for('/old/.git','main'), 'hold')
            with self.assertRaisesRegex(ValueError, 'reenrollment'):
                host.install(['/old/.git'])
            self.assertNotIn('/old/.git', host.read_settings(settings)['projects'])

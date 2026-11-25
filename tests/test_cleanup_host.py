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
            (path / 'file').write_bytes(b'fixture')
            with patch('scratch_store.time.time', return_value=100):
                store.close(ns, 'old')
        preview = host.sweep(self.settings)
        self.assertEqual(preview['eligible_tasks'], 1)
        self.assertEqual(preview['eligible'][0]['task'], 'old')
        self.assertFalse((self.base / 'last-sweep.json').exists())
        result = host.sweep(self.settings, apply=True)
        self.assertEqual((result['deleted_tasks'], result['deleted_bytes']), (1, 7))
        self.assertTrue((scratch / 'tasks' / other / 'old' / 'file').exists())
        host.sweep(self.settings, apply=True)
        self.assertEqual(json.loads((self.base / 'last-sweep.json').read_text())['deleted_tasks'], 0)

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

"""Exercise verified session closeout and the scheduled runner in private fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'))
import cleanup_host as host
import scratch_store as storage
import scratch_policy as policy

WEEK = storage.RETENTION_SECONDS


class SelectiveCleanupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.archive = self.base / 'saved'
        self.archive.mkdir()
        self.store = storage.Store(self.base / 'store')
        self.store.init_root()
        self.ns = host.namespace_for('/repo/.git', 'main')
        self.task = 'task'
        self.root = self.store.open_task(self.ns, self.task)
        self.settings = self.base / 'settings.json'
        host.atomic_file(self.settings, host.json_bytes(dict(version=1, root=str(self.store.root),
                                                          projects={'/repo/.git': ['main']})))
        self.module = self.root / 'compiler-cache' / 'Kit.pcm'
        self.module.write_bytes(b'CPCHdata')
        self.report = self.root / 'copies' / 'report.xlsx'
        self.probe = self.root / 'temporary' / 'check.py'

    def finish(self):
        with patch.object(storage.time, 'time', return_value=1000):
            return self.store.finish(self.ns, self.task)

    def sweep(self, age, apply=True):
        with patch.object(storage.time, 'time', return_value=1000 + age):
            return host.sweep(self.settings, apply=apply)

    def verify(self, age=0):
        with patch.object(storage.time, 'time', return_value=1000 + age):
            return self.store.verify_copies(self.ns, self.task, self.archive)

    def test_mixed_task_without_backup_or_suffix_guessing(self):
        self.report.write_text('original')
        self.probe.write_text('test')
        for rel in ('temporary/critical.sqlite','temporary/backup.zip','result.png','outside.pcm',
                    'temporary/business.xlsx','temporary/unique','compiler-cache/invalid.pcm'):
            (self.root / rel).write_text('save')
        (self.root / 'compiler-cache' / 'Kit.swiftmodule').write_bytes(bytes.fromhex('e29ca80e') + b'bits')
        self.assertEqual(self.finish()['deleted_files'], 2)
        self.assertFalse(self.module.exists())
        self.assertEqual(self.sweep(WEEK - 1)['deleted_files'], 0)
        preview = self.sweep(WEEK, False)
        self.assertEqual(preview['eligible_files'], 1)
        self.assertFalse(preview['eligible'][0]['whole_task'])
        self.assertEqual(preview['protected_files'], 8)
        self.assertTrue(self.probe.exists())
        result = self.sweep(WEEK)
        self.assertEqual((result['deleted_files'],result['deleted_tasks'],result['deleted_bytes']), (1,0,4))
        self.assertFalse(self.probe.exists())
        self.assertEqual(self.sweep(WEEK+1)['deleted_files'], 0)
        self.assertEqual(self.report.read_text(), 'original')
        self.assertEqual(self.store.review(self.ns,self.task)['files'], 8)

    def test_copies_need_matching_destination_and_full_week_after_verification(self):
        self.report.write_text('ledger')
        self.probe.write_text('script')
        self.finish()
        other = self.archive / self.report.name
        other.write_text('wrong!')
        with self.assertRaises(ValueError):
            self.verify()
        with self.assertRaises(ValueError):
            self.store.verify_copies(self.ns, self.task, self.root/'copies')
        other.write_text('ledger')
        self.assertEqual(self.verify(10)['verified'], 1)
        self.assertEqual(self.verify(15)['eligible_after'], WEEK+1010)
        self.assertEqual(self.sweep(WEEK)['deleted_files'],1)
        self.assertTrue(self.report.exists())
        self.assertEqual(self.sweep(WEEK+10)['deleted_tasks'], 1)
        self.assertFalse(self.root.exists())
        self.assertEqual(other.read_text(), 'ledger')

    def test_sibling_cannot_serve_as_a_durable_copy_even_via_ancestor(self):
        sibling = self.store.open_task(self.ns, 'active')
        saved = sibling / 'temporary' / 'report.xlsx'
        saved.write_text('only other copy')
        nested = self.root / 'copies' / saved.relative_to(self.base)
        nested.parent.mkdir(parents=True)
        nested.write_text('only other copy')
        self.finish()
        with self.assertRaisesRegex(ValueError, 'managed storage'):
            self.store.verify_copies(self.ns, self.task, self.base)
        self.assertEqual(self.sweep(WEEK)['deleted_files'], 0)
        self.assertTrue(nested.exists())
        self.assertTrue(saved.exists())

    def test_durable_copy_rejects_filesystem_case_alias(self):
        sibling = self.store.open_task(self.ns, 'active')
        location = sibling / 'temporary'
        (location / 'report.xlsx').write_text('only other copy')
        self.report.write_text('only other copy')
        self.finish()
        alias = self.base / 'STORE' / location.relative_to(self.store.root)
        if alias.exists():
            self.assertTrue(alias.samefile(location))
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.store.verify_copies(self.ns, self.task, alias)
        self.assertEqual(self.sweep(WEEK)['deleted_files'], 0)
        self.assertTrue(self.report.exists())

    def test_durable_copy_disappears_changes_or_becomes_link(self):
        self.report.write_text('ledger')
        other = self.archive / self.report.name
        other.write_text('ledger')
        self.finish()
        self.verify()
        other.unlink()
        self.assertEqual(self.sweep(WEEK)['deleted_files'],0)
        other.symlink_to(self.report)
        self.assertEqual(self.sweep(WEEK+1)['deleted_files'],0)
        other.unlink()
        other.write_text('change')
        self.assertEqual(self.sweep(WEEK+2)['deleted_files'],0)
        self.assertEqual(self.report.read_text(),'ledger')

    def test_late_edits_invalidate_proof_and_reset_timer(self):
        self.report.write_text('original')
        (self.archive/self.report.name).write_text('original')
        self.probe.write_text('script')
        self.finish()
        self.verify()
        time.sleep(.01)
        self.report.write_text('original')
        self.assertEqual(self.sweep(WEEK)['skipped']['modified'],1)
        self.assertEqual(self.sweep(2*WEEK-1)['deleted_files'],0)
        self.assertEqual(self.sweep(2*WEEK)['deleted_files'],1)
        self.assertTrue(self.report.exists())
        self.assertFalse(self.probe.exists())

    def test_closeout_targets_only_one_task_and_defers_on_unknown_use(self):
        sibling=self.store.open_task(self.ns,'sibling')
        second=sibling/'compiler-cache/Other.pcm'
        second.write_bytes(b'CPCHdata')
        self.store.close(self.ns,'sibling')
        with patch.object(policy,'visible_use',side_effect=OSError('unknown')):
            self.assertEqual(self.finish()['skipped']['use_unknown'],1)
        self.assertTrue(self.module.exists())
        self.assertEqual(self.finish()['deleted_files'],1)
        self.assertFalse(self.module.exists())
        self.assertTrue(second.exists())
        self.assertEqual(self.store.sweep(apply=True)['deleted_files'],1)

    def test_open_reader_blocks_both_fast_and_scheduled_deletion(self):
        code = 'import sys; f=open(sys.argv[1],"rb"); print("ready",flush=True); sys.stdin.readline()'
        with subprocess.Popen([sys.executable,'-B','-c',code,str(self.module)],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE) as reader:
            try:
                self.assertEqual(reader.stdout.readline(),b'ready\n')
                self.assertTrue(policy.visible_use(self.root))
                self.assertEqual(self.finish()['skipped']['active'],1)
                self.assertEqual(self.sweep(WEEK)['skipped']['active'],1)
                self.assertTrue(self.module.exists())
            finally:
                reader.communicate(b'done\n',timeout=5)
        self.assertEqual(self.sweep(WEEK)['deleted_tasks'],1)

    def test_restricted_process_link_does_not_hide_visible_reader_or_allow_blind_removal(self):
        from unittest.mock import MagicMock
        process = MagicMock()
        process.name = '99999999'
        process.stat.return_value.st_uid = os.getuid()
        descriptors = process.__truediv__.return_value
        descriptors.stat.return_value.st_uid = os.getuid()
        descriptors.iterdir.return_value = [Path('/synthetic/descriptor')]
        with patch.object(policy.sys, 'platform', 'linux'), patch.object(Path,'iterdir',return_value=[process]):
            with patch.object(policy.os,'readlink',side_effect=[PermissionError(),str(self.module)]):
                self.assertTrue(policy.visible_use(self.root))
            with patch.object(policy.os,'readlink',side_effect=PermissionError()):
                with self.assertRaises(OSError):
                    policy.visible_use(self.root)

    def test_no_pruning_while_open_held_linked_or_on_replaced_area(self):
        self.assertEqual(self.sweep(4*WEEK)['deleted_files'],0)
        self.store.keep(self.ns,self.task)
        self.assertEqual(self.finish()['skipped']['kept'],1)
        self.store.release(self.ns,self.task)
        link = self.root / 'temporary/link'
        link.symlink_to(self.archive)
        self.assertEqual(self.finish()['skipped']['symlink'],1)
        self.assertTrue(self.module.exists())
        link.unlink()
        self.store.reopen(self.ns,self.task)
        self.module.parent.rename(self.root/'former')
        self.module.parent.mkdir(mode=0o700)
        self.module.write_bytes(b'CPCHdata')
        with self.assertRaises(storage.UnsafeStoreError):
            self.store.run(self.ns,self.task,['true'])
        self.assertEqual(self.finish()['deleted_files'],0)
        self.assertEqual(self.sweep(WEEK)['deleted_files'],0)
        self.assertTrue(self.module.exists())

    def test_upgraded_worker_keeps_preexisting_unsorted_payload(self):
        state=self.store.root/'state'/self.ns/'task.json'
        data=json.loads(state.read_text())
        data.pop('areas')
        self.store._write_json(state,data)
        self.assertEqual(self.finish()['deleted_files'],0)
        self.assertEqual(self.sweep(WEEK)['deleted_files'],0)
        self.assertTrue(self.module.exists())

    def test_packaged_daily_job_in_an_isolated_home(self):
        self.probe.write_text('keep one week')
        self.store.close(self.ns,self.task)
        home=self.base / 'home'
        runtime=home/'Library/Application Support/Vibestack Cleanup'
        runtime.mkdir(parents=True,mode=0o700)
        host.atomic_file(runtime/'settings.json',self.settings.read_bytes())
        host.runtime(runtime)
        args=[sys.executable,'-B',str(runtime/'current/cleanup_host.py'),'sweep']
        def run(*options):
            return json.loads(subprocess.check_output([*args,*options],env=dict(os.environ, HOME=str(home))))
        self.assertEqual(run()['eligible_files'],1)
        self.assertTrue(self.module.exists())
        self.assertEqual(run('--apply')['deleted_files'],1)
        self.assertFalse(self.module.exists())
        self.assertTrue(self.probe.exists())
        self.assertEqual(run('--apply')['deleted_files'],0)

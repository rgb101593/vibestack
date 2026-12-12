import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts/scratch_store.py'
sys.path.insert(0, str(MODULE.parent))
spec = importlib.util.spec_from_file_location('scratch_store', MODULE)
scratch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scratch)
NS = 'a' * 64


class ScratchStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / 'private'
        self.store = scratch.Store(self.root)
        self.store.init_root()

    def task(self, name='task'):
        return self.store.open_task(NS, name)

    def close_at(self, when, name='task'):
        with patch.object(scratch.time, 'time', return_value=when):
            self.store.close(NS, name)

    def sweep_at(self, when, apply=False):
        with patch.object(scratch.time, 'time', return_value=when):
            return self.store.sweep(apply)

    def test_bootstrap_refuses_populated_or_replaced_root(self):
        with self.assertRaises(scratch.UnsafeStoreError):
            self.store.init_root()
        other = Path(self.tmp.name).resolve() / 'populated'
        other.mkdir(mode=0o700)
        (other / 'legacy').write_text('keep')
        with self.assertRaises(scratch.UnsafeStoreError):
            scratch.Store(other).init_root()
        self.root.rename(self.root.with_name('old'))
        self.root.mkdir(mode=0o700)
        with self.assertRaises((OSError, scratch.UnsafeStoreError)):
            self.store.sweep()

    def test_boundary_repeat_close_and_apply(self):
        p = self.task()
        (p / 'temporary/file.log').write_bytes(b'12345')
        self.close_at(1000)
        self.close_at(2000)
        self.assertEqual(self.sweep_at(1000 + scratch.RETENTION_SECONDS - 1)['eligible_tasks'], 0)
        preview = self.sweep_at(1000 + scratch.RETENTION_SECONDS)
        self.assertEqual((preview['eligible_tasks'], preview['eligible_bytes']), (1, 5))
        self.assertTrue(p.exists())
        result = self.sweep_at(1000 + scratch.RETENTION_SECONDS, True)
        self.assertEqual((result['deleted_tasks'], result['deleted_bytes']), (1, 5))
        self.assertFalse(p.exists())

    def test_direct_late_write_restarts_retention_even_if_backdated(self):
        p = self.task()
        (p / 'nested').mkdir()
        file = p / 'temporary/result.log'
        file.write_bytes(b'ab')
        self.close_at(1000)
        import time
        time.sleep(.01)
        file.write_bytes(b'cd')
        os.utime(file, (10, 10))
        due = 1000 + scratch.RETENTION_SECONDS
        self.assertEqual(self.sweep_at(due)['skipped']['modified'], 1)
        self.assertEqual(self.sweep_at(due, True)['skipped']['modified'], 1)
        self.assertTrue(file.exists())
        self.assertEqual(self.sweep_at(due + scratch.RETENTION_SECONDS - 1, True)['deleted_tasks'], 0)
        self.assertEqual(self.sweep_at(due + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 1)

    def test_legacy_review_requires_exact_snapshot_and_migration_keeps_payload(self):
        p = self.task()
        file = p / 'file'
        file.write_text('keep')
        self.close_at(1)
        state = self.root / 'state' / NS / 'task.json'
        row = self.store._read_json(state)
        row.pop('volume_uuid', None)
        row.update(dev=-1, lock_dev=-1)
        self.store._write_json(state, row)
        volume = self.store._volume(self.root.stat().st_dev) or 'test-volume'
        with patch.object(self.store, '_volume', return_value=volume):
            first = self.store.review(NS, 'task')
            self.assertTrue(first['legacy'])
            self.assertEqual(row, self.store._read_json(state))
            file.write_text('changed after preview')
            with self.assertRaises(scratch.UnsafeStoreError):
                self.store.review(NS, 'task', approved_digest=first['review_digest'])
            (p/'link').symlink_to(file)
            self.assertIsNone(self.store.review(NS, 'task')['review_digest'])
            with self.assertRaises(scratch.UnsafeStoreError):
                self.store.review(NS, 'task', approved_digest=first['review_digest'])
            (p/'link').unlink()
            approval = self.store.review(NS, 'task')['review_digest']
            self.assertTrue(self.store.review(NS, 'task', approved_digest=approval)['kept'])
            self.assertIsNone(self.store._read_json(state)['closed_at'])
            self.assertEqual(self.store.sweep(True)['deleted_tasks'], 0)
            self.assertEqual(file.read_text(), 'changed after preview')

    def test_keep_release_and_reopen(self):
        p = self.task()
        self.store.keep(NS, 'task')
        self.close_at(1000)
        self.assertEqual(self.sweep_at(999999)['skipped']['kept'], 1)
        self.store.reopen(NS, 'task')
        self.close_at(2000)
        self.assertEqual(self.sweep_at(999999)['skipped']['kept'], 1)
        self.store.release(NS, 'task')
        self.assertEqual(self.sweep_at(999999)['skipped']['unconfirmed'], 1)
        self.close_at(999999)
        self.assertEqual(self.sweep_at(999999 + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 1)
        self.assertFalse(p.exists())

    def test_reconcile_device_checks_volume_nonce_inodes_and_lease_without_deletion(self):
        with patch.object(scratch, 'volume_uuid', return_value='33ed46a1-a950-44ad-ac44-10ee103e32f6'):
            # Use a fresh root marker with the fixture volume identity.
            self.root = self.root.with_name('volume')
            self.store = scratch.Store(self.root)
            self.store.init_root()
            for name in ('ok', 'kept', 'busy', 'legacy', 'wrongvolume', 'wronginode', 'wrongnonce'):
                folder = self.task(name)
                (folder / 'temporary/file.log').write_bytes(b'persist')
                self.close_at(1, name)
                if name == 'kept':
                    self.store.keep(NS, name)
                file = self.root / 'state' / NS / (name + '.json')
                row = self.store._read_json(file)
                row['lock_dev'] = row['dev'] = -1
                if name == 'legacy':
                    del row['volume_uuid']
                if name == 'wrongvolume':
                    row['volume_uuid'] = 'another-volume'
                if name == 'wronginode':
                    row['ino'] += 1
                if name == 'wrongnonce':
                    self.store._write_json(folder / scratch._OWNER_MARKER, {'nonce':'another'})
                self.store._write_json(file, row)
            lock = self.root / 'locks' / NS / 'busy.lock'
            state = self.root / 'state' / NS / 'ok.json'
            with self.store._lock(lock, exclusive=False):
                before = state.read_bytes()
                preview = self.store.sweep(identity_only=True)
                self.assertEqual(state.read_bytes(), before)
                self.assertEqual(preview['identity_updates'], 2)
                fixed = self.store.sweep(apply=True, identity_only=True)
                self.assertEqual(fixed['skipped']['active'], 1)
                self.assertEqual(fixed['skipped']['device_changed'], 1)
                self.assertEqual(fixed['skipped']['volume_unverified'], 1)
                self.assertEqual(fixed['deleted_tasks'], 0)
                self.assertEqual(self.store._read_json(state)['closed_at'], 1)
                self.assertEqual(self.store.sweep(apply=True)['deleted_tasks'], 1)
            for name in ('kept', 'busy', 'legacy', 'wrongvolume', 'wronginode', 'wrongnonce'):
                self.assertTrue((self.root / 'tasks' / NS / name / 'temporary/file.log').is_file())

    def test_absent_task_does_not_create(self):
        with self.assertRaises(FileNotFoundError):
            self.store.reopen(NS, 'missing')
        self.assertFalse((self.root / 'tasks' / NS).exists())
        with self.assertRaises(ValueError):
            self.store.open_task(NS, '../escape')

    def test_symlink_git_hardlink_and_special_file_skip_whole_task(self):
        outside = Path(self.tmp.name) / 'outside'
        outside.write_text('safe')
        for name, kind in [('symlink', 'symlink'), ('git', 'git'), ('hard', 'hardlink'), ('pipe', 'special_file')]:
            p = self.task(name)
            (p / 'keep').write_text('keep')
            if kind == 'symlink':
                (p / 'unsafe').symlink_to(outside)
            elif kind == 'git':
                (p / '.git').write_text('gitdir')
            elif kind == 'hardlink':
                os.link(outside, p / 'unsafe')
            else:
                os.mkfifo(p / 'unsafe')
            self.close_at(1, name)
        result = self.sweep_at(1 + scratch.RETENTION_SECONDS, True)
        for reason in ('symlink', 'git', 'hardlink', 'special_file'):
            self.assertEqual(result['skipped'][reason], 1)
        self.assertEqual(result['deleted_tasks'], 0)
        self.assertEqual(outside.read_text(), 'safe')
        for name in ('symlink', 'git', 'hard', 'pipe'):
            self.assertTrue((self.root / 'tasks' / NS / name / 'keep').exists())

    def test_replaced_payload_is_never_adopted(self):
        p = self.task()
        self.close_at(1)
        p.rename(p.with_name('original'))
        p.mkdir()
        (p / 'unknown').write_text('keep')
        self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 0)
        self.assertTrue((p / 'unknown').exists())

    def test_substituted_ownership_markers_protect_even_matching_inodes(self):
        for name in ("marker", "lock"):
            payload = self.task(name)
            (payload / "user-file").write_text("keep")
            self.close_at(1, name)
            if name == "marker":
                (payload / scratch._OWNER_MARKER).write_text('{"nonce":"different"}')
            else:
                (self.root / "locks" / NS / "lock.lock").write_bytes(b"different")
            self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)["deleted_tasks"], 0)
            self.assertTrue((payload / "user-file").exists())

    def test_failed_final_rmdir_retains_ownership_for_retry(self):
        payload = self.task()
        self.close_at(1)
        original = os.rmdir
        def fail(path, *args, **kwargs):
            if path == payload:
                raise PermissionError("simulated")
            return original(path, *args, **kwargs)
        with patch.object(scratch.os, "rmdir", side_effect=fail):
            self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)["deleted_tasks"], 0)
        self.assertTrue((payload / scratch._OWNER_MARKER).is_file())
        self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)["deleted_tasks"], 1)

    def test_shared_lease_excludes_sweep_and_close(self):
        p = self.task()
        self.close_at(1)
        self.store.reopen(NS, 'task')
        with self.store.lease(NS, 'task') as leased:
            self.assertEqual(leased, p)
            # Simulate a stale closed record from an earlier lifecycle while lease is held.
            state = self.root / 'state' / NS / 'task.json'
            record = self.store._read_json(state)
            record['closed_at'] = 1
            self.store._write_json(state, record)
            self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)['skipped']['active'], 1)
            with self.assertRaises(BlockingIOError):
                self.store.close(NS, 'task')
        self.assertTrue(p.exists())
        self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 1)

    def test_interrupted_removal_preserves_record_for_retry(self):
        p = self.task()
        (p / 'temporary/file.log').write_text('abc')
        self.close_at(1)
        original = scratch.Store._walk
        def interrupt(fd, dev, remove=False, **kwargs):
            result = original(fd, dev, remove, **kwargs)
            if remove:
                raise OSError('simulated interruption')
            return result
        with patch.object(scratch.Store, '_walk', side_effect=interrupt):
            self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 0)
        self.assertTrue((self.root / 'state' / NS / 'task.json').exists())
        self.assertTrue(p.exists())
        self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 1)

    def test_ensure_open_under_active_lease_and_assert_idle(self):
        p = self.task()
        with self.store.lease(NS, 'task'):
            self.assertEqual(self.store.ensure_open(NS, 'task'), p)
            with self.assertRaises(BlockingIOError):
                self.store.assert_idle(NS, 'task')
        self.close_at(1)
        self.store.assert_idle(NS, 'task')
        self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS)['eligible_tasks'], 1)
        self.assertEqual(self.store.ensure_open(NS, 'task'), p)
        self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS)['eligible_tasks'], 0)

    def test_ensure_open_distinguishes_missing_and_damaged(self):
        with self.assertRaises(FileNotFoundError):
            self.store.ensure_open(NS, 'missing')
        p = self.task()
        lock = self.root / 'locks' / NS / 'task.lock'
        lock.unlink()
        with self.assertRaises(scratch.UnsafeStoreError):
            self.store.ensure_open(NS, 'task')
        self.assertTrue(p.exists())
        (self.root / '.scratch-root.json').unlink()
        with self.assertRaises(scratch.UnsafeStoreError):
            self.store.ensure_open(NS, 'task')

    def test_fifo_metadata_and_lock_are_rejected_without_blocking(self):
        self.task()
        state = self.root / 'state' / NS / 'task.json'
        state.unlink()
        os.mkfifo(state)
        self.assertEqual(self.sweep_at(999999, True)['deleted_tasks'], 0)
        with self.assertRaises(scratch.UnsafeStoreError):
            self.store.ensure_open(NS, 'task')
        state.unlink()
        lock = self.root / 'locks' / NS / 'task.lock'
        lock.unlink()
        os.mkfifo(lock)
        self.assertEqual(self.sweep_at(999999, True)['deleted_tasks'], 0)
        root_marker = self.root / '.scratch-root.json'
        root_marker.unlink()
        os.mkfifo(root_marker)
        with self.assertRaises(scratch.UnsafeStoreError):
            self.store.sweep()

    def test_bare_git_and_intermediate_mount_are_skipped(self):
        p = self.task()
        repo = p / 'bare'
        repo.mkdir()
        (repo / 'HEAD').write_text('ref: refs/heads/main')
        (repo / 'objects').mkdir()
        (repo / 'refs').mkdir()
        self.close_at(1)
        result = self.sweep_at(1 + scratch.RETENTION_SECONDS, True)
        self.assertEqual(result['skipped']['git'], 1)
        self.assertTrue((repo / 'HEAD').exists())
        clean = self.task('clean')
        (clean / 'keep').write_text('safe')
        self.close_at(1, 'clean')
        for intermediate in (self.root / 'tasks', self.root / 'tasks' / NS,
                             self.root / 'state', self.root / 'state' / NS,
                             self.root / 'locks' / NS):
            with self.subTest(intermediate=intermediate):
                with patch.object(scratch.Store, '_mountpoints', return_value={str(intermediate)}):
                    try:
                        self.sweep_at(1 + scratch.RETENTION_SECONDS, True)
                    except scratch.UnsafeStoreError:
                        pass
                self.assertTrue((repo / 'HEAD').exists())
                self.assertTrue((clean / 'keep').exists())

    def test_ledger_task_ids_and_invalid_components(self):
        p = self.task('task.v1')
        self.close_at(1, 'task.v1')
        self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 1)
        self.assertFalse(p.exists())
        for task in ('..', 'task..v1', 'task/escape', '.hidden', 'a' * 129):
            with self.subTest(task=task), self.assertRaises(ValueError):
                self.store.open_task(NS, task)

    def test_removed_payload_with_failed_state_unlink_retries_safely(self):
        p = self.task()
        (p / 'temporary/item.log').write_text('data')
        self.close_at(1)
        state = self.root / 'state' / NS / 'task.json'
        unlink = os.unlink
        def fail_state(path, *args, **kwargs):
            if path == state:
                raise PermissionError('simulated state unlink failure')
            return unlink(path, *args, **kwargs)
        with patch.object(scratch.os, 'unlink', side_effect=fail_state):
            self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 0)
        self.assertFalse(p.exists())
        self.assertTrue(state.exists())
        # A replaced lock cannot authorize even the metadata-only retry.
        lock = self.root / 'locks' / NS / 'task.lock'
        original_lock = lock.with_name('original.lock')
        lock.rename(original_lock)
        lock.touch(mode=0o600)
        self.sweep_at(1 + scratch.RETENTION_SECONDS, True)
        self.assertTrue(state.exists())
        lock.unlink()
        original_lock.rename(lock)
        # A replacement payload is unrecognized and is never removed.
        p.mkdir()
        (p / 'unknown').write_text('keep')
        result = self.sweep_at(1 + scratch.RETENTION_SECONDS, True)
        self.assertEqual(result['deleted_tasks'], 0)
        self.assertTrue((p / 'unknown').exists())
        self.assertTrue(state.exists())
        (p / 'unknown').unlink()
        p.rmdir()
        result = self.sweep_at(1 + scratch.RETENTION_SECONDS, True)
        self.assertEqual(result['skipped']['missing_payload'], 1)
        self.assertFalse(state.exists())

    def test_inaccessible_directory_preflight_keeps_whole_task(self):
        p = self.task()
        (p / 'first').write_text('safe')
        (p / 'locked').mkdir()
        self.close_at(1)
        access = os.access
        def deny(path, mode, **kwargs):
            if path == '.':
                return False
            return access(path, mode, **kwargs)
        with patch.object(scratch.os, 'access', side_effect=deny):
            result = self.sweep_at(1 + scratch.RETENTION_SECONDS, True)
        self.assertEqual(result['skipped']['permission'], 1)
        self.assertTrue((p / 'first').exists())

    def test_replaced_lock_cannot_authorize_cleanup(self):
        p = self.task()
        (p / 'keep').write_text('safe')
        self.close_at(1)
        lock = self.root / 'locks' / NS / 'task.lock'
        lock.rename(lock.with_name('old.lock'))
        lock.touch(mode=0o600)
        self.assertEqual(self.sweep_at(1 + scratch.RETENTION_SECONDS, True)['deleted_tasks'], 0)
        self.assertTrue((p / 'keep').exists())
        with self.assertRaises(scratch.UnsafeStoreError):
            self.store.reopen(NS, 'task')

    def test_mount_and_namespace_filter(self):
        p = self.task()
        (p / 'mounted').mkdir()
        (p / 'mounted' / 'keep').write_text('safe')
        self.close_at(1)
        with patch.object(scratch.Store, '_mountpoints', return_value={str(p / 'mounted')}):
            result = self.sweep_at(1 + scratch.RETENTION_SECONDS, True)
        self.assertEqual(result['skipped']['mount'], 1)
        self.assertTrue((p / 'mounted' / 'keep').exists())
        with patch.object(scratch.time, 'time', return_value=1 + scratch.RETENTION_SECONDS):
            result = self.store.sweep(True, namespaces=frozenset({'b' * 64}))
        self.assertEqual(result['skipped']['unregistered_namespace'], 1)
        self.assertTrue(p.exists())

    def test_run_reopens_and_uses_task_directory(self):
        p = self.task()
        self.close_at(1)
        with self.assertRaises(scratch.UnsafeStoreError):
            self.store.run(NS, 'task', [sys.executable, '-c', 'pass'])
        self.store.reopen(NS, 'task')
        result = self.store.run(NS, 'task', [sys.executable, '-c', "from pathlib import Path; Path('result').write_text('ok')"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual((p / 'result').read_text(), 'ok')
        self.assertEqual(self.sweep_at(999999)['skipped']['unconfirmed'], 1)


if __name__ == '__main__':
    unittest.main()

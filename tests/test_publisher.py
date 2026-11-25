import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts/publisher.py'
spec = importlib.util.spec_from_file_location('publisher', SCRIPT)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class FakeDropbox:
    def __init__(self):
        self.files = {}
        self.serial = 0
        self.log = []
        self.fail_path = None
        self.lost_path = None
        self.lost_delete = None

    def read(self, path):
        item = self.files.get(path)
        return dict(item) if item else None

    def write(self, path, data, rev):
        old = self.files.get(path)
        if (old['rev'] if old else None) != rev:
            raise p.PublicationError('conflict')
        if self.fail_path == path:
            self.fail_path = None
            raise p.PublicationError('injected failure')
        self.serial += 1
        self.files[path] = {'data': data, 'rev': str(self.serial)}
        self.log.append(path)
        if self.lost_path == path:
            self.lost_path = None
            raise p.PublicationError('lost acknowledgment')
        return str(self.serial)

    def delete(self, path, rev):
        old = self.files.get(path)
        if not old or old['rev'] != rev:
            raise p.PublicationError('conflict')
        del self.files[path]
        self.log.append('DELETE ' + path)
        if self.lost_delete == path:
            self.lost_delete = None
            raise p.PublicationError('lost deletion acknowledgment')

    def edit(self, path, data):
        item = self.files.get(path)
        self.write(path, data, item['rev'] if item else None)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name).resolve()
        self.root = '/Reader/Company'
        self.t = FakeDropbox()

    def package(self, files, commit='a' * 40, name='package'):
        folder = self.dir / name
        (folder / 'content').mkdir(parents=True)
        records = {}
        for n, data in files.items():
            path = folder / 'content' / n
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            records[n] = {'sha256': p.sha(data), 'bytes': len(data)}
        (folder / 'manifest.json').write_text(json.dumps({'source_commit': commit, 'files': records}))
        return folder

    def publish(self, folder, journal='j'):
        review = p.prepare(self.t, self.root, folder)
        return p.apply(self.t, self.root, folder, self.dir / journal, review['review_token'])

    def initial(self):
        return self.publish(self.package({'A.md': b'old', 'keep.md': b'keep'}), 'initial')

    def test_update_marker_last_and_added_files(self):
        self.initial()
        folder = self.package({'A.md': b'new', 'new.md': b'added'}, 'b' * 40, 'next')
        self.t.log.clear()
        self.publish(folder, 'update')
        self.assertEqual(self.t.files[self.root + '/A.md']['data'], b'new')
        self.assertEqual(self.t.files[self.root + '/keep.md']['data'], b'keep')
        self.assertEqual(self.t.log[-2:], [self.root + '/' + p.MARKER, self.root + '/' + p.LOCK])
        marker = json.loads(self.t.files[self.root + '/' + p.MARKER]['data'])
        self.assertTrue(marker['complete'])
        self.assertEqual(marker['preserved_older_files'], ['keep.md'])
        self.assertEqual(marker['readbacks']['new.md']['sha256'], p.sha(b'added'))

    def test_reader_edit_and_stale_review_refused(self):
        self.initial()
        folder = self.package({'A.md': b'new'}, 'b' * 40, 'next')
        review = p.prepare(self.t, self.root, folder)
        self.t.edit(self.root + '/A.md', b'my edits')
        with self.assertRaises(p.PublicationError):
            p.apply(self.t, self.root, folder, self.dir / 'update', review['review_token'])
        self.assertEqual(self.t.read(self.root + '/A.md')['data'], b'my edits')

    def test_failure_recovery_and_no_marker_before_readback(self):
        self.initial()
        folder = self.package({'A.md': b'new', 'new.md': b'added'}, 'b' * 40, 'next')
        previous_marker = self.t.read(self.root + '/' + p.MARKER)['data']
        self.t.fail_path = self.root + '/new.md'
        with self.assertRaises(p.PublicationError):
            self.publish(folder, 'update')
        self.assertEqual(self.t.read(self.root + '/' + p.MARKER)['data'], previous_marker)
        self.assertTrue(p.recover(self.t, self.root, self.dir / 'update')['complete'])
        self.assertEqual(self.t.read(self.root + '/new.md')['data'], b'added')

    def test_lost_ack_on_file_marker_and_lock(self):
        for index, suffix in enumerate(['/A.md', '/' + p.MARKER, '/' + p.LOCK]):
            with self.subTest(suffix=suffix):
                t = FakeDropbox()
                folder = self.package({'A.md': b'value'}, name='pkg' + str(index))
                review = p.prepare(t, self.root, folder)
                t.lost_path = self.root + suffix
                journal = self.dir / ('lost' + str(index))
                with self.assertRaises(p.PublicationError):
                    p.apply(t, self.root, folder, journal, review['review_token'])
                self.assertTrue(p.recover(t, self.root, journal)['complete'])
                self.assertTrue(json.loads(t.read(self.root + '/' + p.MARKER)['data'])['complete'])

    def test_recovery_never_overwrites_later_reader_edit(self):
        self.initial()
        folder = self.package({'A.md': b'new', 'B.md': b'added'}, 'b' * 40, 'next')
        self.t.fail_path = self.root + '/B.md'
        with self.assertRaises(p.PublicationError):
            self.publish(folder, 'update')
        self.t.edit(self.root + '/A.md', b'later edit')
        with self.assertRaises(p.PublicationError):
            p.recover(self.t, self.root, self.dir / 'update')
        self.assertEqual(self.t.read(self.root + '/A.md')['data'], b'later edit')

    def test_idempotent_and_finished_journal(self):
        folder = self.package({'A.md': b'v'})
        self.publish(folder)
        self.t.log.clear()
        self.assertTrue(self.publish(folder, 'second')['already_current'])
        self.assertTrue(p.recover(self.t, self.root, self.dir / 'j')['historically_completed'])
        self.assertEqual(self.t.log, [])

    def test_competing_writer_locked(self):
        folder = self.package({'A.md': b'v'})
        review = p.prepare(self.t, self.root, folder)
        self.t.edit(self.root + '/' + p.LOCK, p.stable({'owner': 'someone-else'}))
        with self.assertRaises(p.PublicationError):
            p.apply(self.t, self.root, folder, self.dir / 'j', review['review_token'])
        self.assertIsNone(self.t.read(self.root + '/A.md'))

    def test_unsafe_paths_bad_config_and_symlink(self):
        for name in ('../secret.md', 'folder/.private.md', 'a\\b.md', '_Publication.json', 'x.txt'):
            with self.subTest(name=name), self.assertRaises(p.PublicationError):
                p.safe_name(name)
        config = self.dir / 'config.json'
        for value in ({'dropbox_root': '/'}, {'dropbox_root': '/a/../b'}, {'dropbox_root': '/a', 'url': 'https://bad'}):
            config.write_text(json.dumps(value))
            with self.assertRaises(p.PublicationError):
                p.config_read(config)
        folder = self.package({'A.md': b'a'})
        file = folder / 'content/A.md'
        file.unlink()
        file.symlink_to(self.dir / 'secret')
        with self.assertRaises(p.PublicationError):
            p.load_package(folder)

    def test_rollback_restores_previous_files_marker_and_removes_owned_added(self):
        self.initial()
        marker = self.t.read(self.root + '/' + p.MARKER)['data']
        folder = self.package({'A.md': b'new', 'B.md': b'added'}, 'b' * 40, 'next')
        self.publish(folder, 'update')
        self.assertTrue(p.rollback(self.t, self.root, self.dir / 'update')['rolled_back'])
        self.assertEqual(self.t.read(self.root + '/A.md')['data'], b'old')
        self.assertEqual(self.t.read(self.root + '/keep.md')['data'], b'keep')
        self.assertIsNone(self.t.read(self.root + '/B.md'))
        self.assertEqual(self.t.read(self.root + '/' + p.MARKER)['data'], marker)
        self.assertTrue(p.rollback(self.t, self.root, self.dir / 'update')['historically_rolled_back'])

    def test_rollback_after_partial_upload_and_concurrent_reader_edit(self):
        self.initial()
        folder = self.package({'A.md': b'new', 'B.md': b'added'}, 'b' * 40, 'next')
        self.t.fail_path = self.root + '/B.md'
        with self.assertRaises(p.PublicationError):
            self.publish(folder, 'update')
        self.t.edit(self.root + '/A.md', b'reader edit')
        with self.assertRaises(p.PublicationError):
            p.rollback(self.t, self.root, self.dir / 'update')
        self.assertEqual(self.t.read(self.root + '/A.md')['data'], b'reader edit')
        with self.assertRaises(p.PublicationError):
            p.recover(self.t, self.root, self.dir / 'update')

    def test_uncertain_ack_cannot_justify_rollback_delete(self):
        folder = self.package({'A.md': b'new'})
        self.t.lost_path = self.root + '/A.md'
        with self.assertRaises(p.PublicationError):
            self.publish(folder, 'update')
        with self.assertRaises(p.PublicationError):
            p.rollback(self.t, self.root, self.dir / 'update')
        self.assertEqual(self.t.read(self.root + '/A.md')['data'], b'new')

    def test_rollback_delete_uses_revision_and_detects_newer_edit(self):
        folder = self.package({'A.md': b'new'})
        self.publish(folder, 'update')
        self.t.edit(self.root + '/A.md', b'newer')
        with self.assertRaises(p.PublicationError):
            p.rollback(self.t, self.root, self.dir / 'update')
        self.assertEqual(self.t.read(self.root + '/A.md')['data'], b'newer')

    def test_rollback_recovers_after_lost_delete_acknowledgment(self):
        folder = self.package({'A.md': b'new'})
        self.publish(folder, 'update')
        self.t.lost_delete = self.root + '/A.md'
        with self.assertRaises(p.PublicationError):
            p.rollback(self.t, self.root, self.dir / 'update')
        self.assertIsNone(self.t.read(self.root + '/A.md'))
        self.assertTrue(p.rollback(self.t, self.root, self.dir / 'update')['rolled_back'])
        self.assertIsNone(self.t.read(self.root + '/' + p.MARKER))

    def test_rollback_preflights_marker_before_restoring_files(self):
        self.initial()
        folder = self.package({'A.md': b'new'}, 'b' * 40, 'next')
        self.publish(folder, 'update')
        self.t.edit(self.root + '/' + p.MARKER, b'external change')
        with self.assertRaises(p.PublicationError):
            p.rollback(self.t, self.root, self.dir / 'update')
        self.assertEqual(self.t.read(self.root + '/A.md')['data'], b'new')

    def test_journal_and_lock_symlinks_are_rejected(self):
        folder = self.package({'A.md': b'new'})
        review = p.prepare(self.t, self.root, folder)
        target = self.dir / 'target'
        target.write_text('keep')
        journal = self.dir / 'journal'
        journal.symlink_to(target)
        with self.assertRaises(p.PublicationError):
            p.apply(self.t, self.root, folder, journal, review['review_token'])
        self.assertEqual(target.read_text(), 'keep')
        journal.unlink()
        (self.dir / 'journal.local-lock').unlink()
        (self.dir / 'journal.local-lock').symlink_to(target)
        with self.assertRaises(p.PublicationError):
            p.apply(self.t, self.root, folder, journal, review['review_token'])
        self.assertEqual(target.read_text(), 'keep')

    def test_redirects_are_rejected(self):
        handler = p.RejectRedirects()
        self.assertIsNone(handler.redirect_request(None, None, 302, 'redirect', {}, 'https://evil.invalid'))

    def test_delete_requires_parent_revision(self):
        class TestTransport(p.DropboxTransport):
            def __init__(self):
                self.calls = []
            def _request(self, host, endpoint, data, headers=None):
                self.calls.append((host, endpoint, json.loads(data)))
                return b'{}', {}
        t = TestTransport()
        t.delete('/reader/A.md', 'rev123')
        self.assertEqual(t.calls, [('api', 'delete_v2', {'parent_rev': 'rev123', 'path': '/reader/A.md'})])

    def test_upload_modes_and_hosts(self):
        class TestTransport(p.DropboxTransport):
            def __init__(self):
                self.calls = []
            def _request(self, host, endpoint, data, headers=None):
                self.calls.append((host, endpoint, data, headers))
                return b'{"rev":"r1"}', {}
        t = TestTransport()
        t.write('/a', b'a', None)
        t.write('/a', b'b', 'r1')
        first = json.loads(t.calls[0][3]['Dropbox-API-Arg'])
        second = json.loads(t.calls[1][3]['Dropbox-API-Arg'])
        self.assertEqual(first['mode'], {'.tag': 'add'})
        self.assertEqual(second['mode'], {'.tag': 'update', 'update': 'r1'})
        self.assertFalse(second['autorename'])
        self.assertTrue(second['strict_conflict'])
        self.assertEqual(t.calls[1][0], 'content')

if __name__ == '__main__':
    unittest.main()

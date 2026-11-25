import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'
sys.path.insert(0, str(SCRIPTS))
import publisher
import publishing_queue as q


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name).resolve()
        self.repo = self.dir / 'source'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.test')
        self.git('config', 'user.name', 'Test')
        (self.repo / 'vault').mkdir()
        (self.repo / 'vault' / 'A.md').write_bytes(b'accepted')
        (self.repo / 'vault' / 'B.md').write_bytes(b'also accepted')
        self.git('add', 'vault')
        self.git('commit', '-qm', 'accepted')
        self.commit = self.git('rev-parse', 'HEAD').strip()
        self.git('update-ref', 'refs/remotes/origin/main', self.commit)
        self.pubconfig = self.dir / 'publisher.json'
        self.pubconfig.write_text('{"dropbox_root":"/Test/Reader"}')
        self.c = {'spool': str(self.dir / 'spool'), 'publisher_config': str(self.pubconfig),
                  'credentials': str(self.dir / 'credentials.json'), 'source_repository': str(self.repo),
                  'accepted_ref': 'refs/remotes/origin/main'}
        self.package = self.make_package()

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], capture_output=True, check=True).stdout.decode()

    def make_package(self, name='package', commit=None, files=None):
        folder = self.dir / name
        (folder / 'content').mkdir(parents=True)
        files = files or {'A.md': b'accepted', 'B.md': b'also accepted'}
        records = {}
        for n, data in files.items():
            f = folder / 'content' / n
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
            records[n] = {'sha256': publisher.sha(data), 'bytes': len(data)}
        (folder / 'manifest.json').write_text(json.dumps({'source_commit': commit or self.commit, 'files': records}))
        return folder

    def queue(self, folder=None):
        return q.enqueue(self.c, folder or self.package, 'a' * 64, 'Reviewed by Main')

    def state(self, job_id):
        return q.read_job(Path(self.c['spool']) / job_id)

    def run_worker(self, result=None):
        tokens = mock.Mock(return_value='token-not-stored')
        factory = mock.Mock(return_value=object())
        result = result or {'complete': True, 'source_commit': self.commit}
        with mock.patch.object(publisher, 'apply', return_value=result):
            answer = q.run(self.c, token_provider=tokens, transport_factory=factory)
        return answer, tokens, factory

    def test_enqueue_copies_accepted_package_and_private_review_evidence(self):
        job_id = self.queue()['job_id']
        state = self.state(job_id)
        self.assertEqual(state['review_evidence'], 'Reviewed by Main')
        self.assertEqual(state['review_token'], 'a' * 64)
        self.assertEqual(state['accepted_head'], self.commit)
        self.assertEqual(state['accepted_ref'], 'refs/remotes/origin/main')
        self.assertNotIn('credentials', json.dumps(state))
        (self.package / 'content/A.md').write_bytes(b'modified original')
        self.assertEqual((Path(self.c['spool']) / job_id / 'package/content/A.md').read_bytes(), b'accepted')
        self.assertEqual(Path(self.c['spool']).stat().st_mode & 0o777, 0o700)

    def test_real_publisher_engine_with_in_memory_transport(self):
        class Dropbox:
            def __init__(self):
                self.files = {}
                self.serial = 0
            def read(self, path):
                return self.files.get(path)
            def write(self, path, data, rev):
                previous = self.files.get(path)
                if (previous['rev'] if previous else None) != rev:
                    raise publisher.PublicationError('conflict')
                self.serial += 1
                self.files[path] = {'data': data, 'rev': str(self.serial)}
                return str(self.serial)
        remote = Dropbox()
        review = publisher.prepare(remote, '/Test/Reader', self.package)
        job_id = q.enqueue(self.c, self.package, review['review_token'], 'Reviewed accepted source')['job_id']
        answer = q.run(self.c, mock.Mock(return_value='mock-token'), mock.Mock(return_value=remote))
        self.assertEqual(answer['status'], 'published')
        self.assertEqual(remote.read('/Test/Reader/A.md')['data'], b'accepted')
        self.assertTrue(json.loads(remote.read('/Test/Reader/_Publication.json')['data'])['complete'])
        self.assertTrue(self.state(job_id)['receipt']['current_state_verified'])

    def test_worker_publishes_after_source_repository_becomes_unavailable(self):
        class Dropbox:
            def __init__(self):
                self.files = {}
                self.serial = 0
            def read(self, path):
                return self.files.get(path)
            def write(self, path, data, rev):
                previous = self.files.get(path)
                if (previous['rev'] if previous else None) != rev:
                    raise publisher.PublicationError('conflict')
                self.serial += 1
                self.files[path] = {'data': data, 'rev': str(self.serial)}
                return str(self.serial)
        remote = Dropbox()
        review = publisher.prepare(remote, '/Test/Reader', self.package)
        job_id = q.enqueue(self.c, self.package, review['review_token'], 'Main reviewed accepted source')['job_id']
        self.repo.rename(self.dir / 'unavailable-source')
        with mock.patch.object(q, 'git', side_effect=AssertionError('worker must not call Git')):
            result = q.run(self.c, mock.Mock(return_value='mock-token'), mock.Mock(return_value=remote))
        self.assertEqual(result['status'], 'published')
        self.assertTrue(self.state(job_id)['receipt']['current_state_verified'])
        self.assertEqual(remote.read('/Test/Reader/A.md')['data'], b'accepted')

    def test_rejects_foreign_or_incomplete_package(self):
        for idx, files in enumerate(({'A.md': b'accepted'}, {'A.md': b'changed', 'B.md': b'also accepted'},
                                      {'A.md': b'accepted', 'B.md': b'also accepted', 'C.md': b'extra'})):
            with self.subTest(files=files), self.assertRaises(q.QueueError):
                self.queue(self.make_package('bad' + str(idx), files=files))
        with self.assertRaises(q.QueueError):
            self.queue(self.make_package('foreign', commit='f' * 40))

    def test_rejects_commit_not_ancestor_of_accepted_ref(self):
        (self.repo / 'vault/A.md').write_bytes(b'not accepted')
        self.git('add', 'vault/A.md')
        self.git('commit', '-qm', 'not accepted')
        other = self.git('rev-parse', 'HEAD').strip()
        folder = self.make_package('unaccepted', other, {'A.md': b'not accepted', 'B.md': b'also accepted'})
        with self.assertRaises(q.QueueError):
            self.queue(folder)

    def test_empty_queue_does_not_access_keychain_or_network(self):
        tokens = mock.Mock(side_effect=AssertionError('unexpected keychain'))
        factory = mock.Mock(side_effect=AssertionError('unexpected network'))
        self.assertEqual(q.run(self.c, tokens, factory)['status'], 'idle')
        tokens.assert_not_called()
        factory.assert_not_called()

    def test_publish_persists_current_verification_and_no_secret(self):
        job_id = self.queue()['job_id']
        answer, tokens, factory = self.run_worker()
        self.assertEqual(answer['status'], 'published')
        self.assertTrue(self.state(job_id)['receipt']['current_state_verified'])
        self.assertNotIn('token-not-stored', json.dumps(self.state(job_id)))
        tokens.assert_called_once_with(self.c['credentials'])
        factory.assert_called_once()

    def test_blocked_has_no_background_retry_and_explicit_retry(self):
        first = self.queue()['job_id']
        second = self.queue()['job_id']
        tokens = mock.Mock(return_value='token')
        with mock.patch.object(publisher, 'apply', side_effect=RuntimeError('SECRET')):
            result = q.run(self.c, tokens, mock.Mock(return_value=object()))
        self.assertEqual(result['status'], 'blocked')
        self.assertNotIn('SECRET', json.dumps(result))
        idle_tokens = mock.Mock(side_effect=AssertionError())
        self.assertEqual(q.run(self.c, idle_tokens, mock.Mock())['status'], 'blocked')
        idle_tokens.assert_not_called()
        self.assertEqual(self.state(second)['status'], 'pending')
        q.retry(self.c, first)
        self.assertEqual(self.state(first)['status'], 'pending')

    def test_running_journal_recovers_and_receipt_is_historical(self):
        job_id = self.queue()['job_id']
        folder = Path(self.c['spool']) / job_id
        job = self.state(job_id)
        job['status'] = 'running'
        publisher.save_journal(folder / 'job.json', job)
        publisher.save_journal(folder / 'journal.json', {'complete': True, 'root': '/Test/Reader', 'package': publisher.load_package(folder / 'package')})
        self.git('update-ref', '-d', 'refs/remotes/origin/main')
        with mock.patch.object(publisher, 'recover', return_value={'historically_completed': True, 'current_state_verified': False, 'source_commit': self.commit}) as recovery:
            answer = q.run(self.c, mock.Mock(return_value='token'), mock.Mock(return_value=object()))
        self.assertEqual(answer['status'], 'published')
        self.assertTrue(self.state(job_id)['receipt']['historically_completed'])
        self.assertFalse(self.state(job_id)['receipt']['current_state_verified'])
        recovery.assert_called_once()

    def test_known_reader_conflict_is_recorded_and_unknown_details_are_hidden(self):
        job_id = self.queue()['job_id']
        with mock.patch.object(publisher, 'apply', side_effect=publisher.PublicationError('reader file changed during publication: A.md')):
            result = q.run(self.c, mock.Mock(return_value='token'), mock.Mock(return_value=object()))
        self.assertIn('reader file changed during publication: A.md', result['error'])
        self.assertEqual(self.state(job_id)['error'], result['error'])
        q.retry(self.c, job_id)
        with mock.patch.object(publisher, 'apply', side_effect=RuntimeError('DO NOT LOG SECRET')):
            result = q.run(self.c, mock.Mock(return_value='token'), mock.Mock(return_value=object()))
        self.assertNotIn('DO NOT LOG SECRET', result['error'])
        self.assertNotIn('DO NOT LOG SECRET', self.state(job_id)['error'])

    def test_retry_rejects_started_rollback(self):
        job_id = self.queue()['job_id']
        folder = Path(self.c['spool']) / job_id
        job = self.state(job_id)
        job['status'] = 'blocked'
        publisher.save_journal(folder / 'job.json', job)
        publisher.save_journal(folder / 'journal.json', {'rollback_started': True})
        with self.assertRaises(q.QueueError):
            q.retry(self.c, job_id)
        self.assertEqual(self.state(job_id)['status'], 'blocked')

    def test_tampered_snapshot_blocks_before_keychain(self):
        job_id = self.queue()['job_id']
        file = Path(self.c['spool']) / job_id / 'package/content/A.md'
        file.chmod(0o600)
        file.write_bytes(b'changed')
        tokens = mock.Mock(side_effect=AssertionError())
        self.assertEqual(q.run(self.c, tokens, mock.Mock())['status'], 'blocked')
        tokens.assert_not_called()

    def test_private_runtime_and_review_required(self):
        config_path = self.dir / 'runtime.json'
        config_path.write_text(json.dumps(self.c))
        config_path.chmod(0o644)
        with self.assertRaises(q.QueueError):
            q.config(config_path)
        config_path.chmod(0o600)
        self.assertEqual(q.config(config_path), self.c)
        for token, evidence in [('a' * 64, ''), ('bad', 'approved')]:
            with self.assertRaises(q.QueueError):
                q.enqueue(self.c, self.package, token, evidence)

if __name__ == '__main__':
    unittest.main()

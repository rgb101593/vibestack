"""Migration, cold history and recovery through the real project lock."""
import concurrent.futures
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_vibestack
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'))
import vibestack as v
import workflow as w


def entry(state='open'):
    return dict(state=state, objective='Compare rows', authority='User', evidence=['Readback'],
                documents={'guide': {'state': 'not_needed'}}, routing={'route': 'main'},
                packet=None, history=[{'action': 'route', 'at': '2026-01-01T00:00:00+00:00',
                                       'evidence': ['x' * 990]}] * 3)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_vibestack.VibestackTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.root = str(self.fixture.repo.resolve())
        v.install(self.root, 'main-1', None, 'local')
        self.path = self.fixture.common / 'vibestack/commitments/main-1.json'

    def seed(self, rows):
        v.atomic_write(self.path, v.encoded(dict(tasks=rows, version=9)))

    def add(self, key, version=9):
        return w.mutate(self.root, 'main-1', version, dict(action='add', task_id=key,
                        objective='Read chart', authority='Request'))

    def read(self):
        return w.read(self.root, 'main-1')

    def test_capacity_and_concurrent_updates(self):
        rows = {str(i): entry('blocked' if i % 2 else 'done') for i in range(203)}
        self.seed(rows)
        self.assertGreater(self.path.stat().st_size, 256000)
        def writer(key):
            try:
                return self.add(key)['version']
            except v.Conflict:
                return 'conflict'
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            result = list(pool.map(writer, ['first', 'second']))
        self.assertCountEqual(result, [10, 'conflict'])
        index = json.loads(self.path.read_text())
        self.assertEqual(102, len(index['archive']))
        self.assertLess(self.path.stat().st_size, 40000)
        original = self.read()['tasks']
        self.assertEqual(204, len(original))
        self.assertEqual(rows, {k: original[k] for k in rows})
        with self.assertRaisesRegex(v.Conflict, 'exists'):
            self.add('0', 10)
        w.mutate(self.root, 'main-1', 10, dict(task_id='0', action='state', state='open', evidence=['Change']))
        self.assertEqual('open', self.read()['tasks']['0']['state'])
        self.assertNotIn('0', json.loads(self.path.read_text())['archive'])

    def test_interrupted_migration_and_update(self):
        self.seed({'hold': entry('blocked')})
        write = v.atomic_write
        def crash(path, *args):
            if path.resolve() == self.path.resolve():
                raise OSError('interrupted')
            return write(path, *args)
        for version in [9, 10]:
            before = self.read()
            with patch.object(v, 'atomic_write', side_effect=crash), self.assertRaises(OSError):
                self.add('never-committed', version)
            self.assertEqual(before, self.read())
            self.add('ok-' + str(version), version)
            self.assertNotIn('never-committed', self.read()['tasks'])
            self.assertEqual(len(self.read()['tasks']), len(list(self.path.with_suffix('.records').glob('*.json'))))

    def test_obligations_and_compaction(self):
        self.seed({'queued': dict(entry('done'), documents={'guide': {'state': 'queued'}}),
                   'returned': dict(entry('cancelled'), packet={'state': 'returned'}),
                   'linked': dict(entry('done'), issue={'state': 'open'}),
                   'worker': dict(entry('done'), workers={'a': {'state': 'bound'}}),
                   'held': entry('blocked'), 'settled': entry('done'), 'cleanup': entry('done')})
        import task_store
        with patch('scratch.retention', side_effect=lambda c,s,k: 'undecided' if k=='cleanup' else 'absent'):
            with patch.object(task_store, 'now', return_value=100):
                self.add('new')
            self.assertEqual({'settled'}, set(json.loads(self.path.read_text())['archive']))
            with patch.object(task_store, 'now', return_value=100+7*86400-1):
                self.add('later', 10)
            self.assertEqual(3, len(self.read()['tasks']['settled']['history']))
            with patch.object(task_store, 'now', return_value=100+7*86400):
                self.add('after', 11)
            rows = self.read()['tasks']
            self.assertEqual(1, len(rows['settled']['history']))
            self.assertEqual(['Readback'], rows['settled']['evidence'])
            self.assertEqual(3, len(rows['held']['history']))
            self.assertEqual(3, len(rows['queued']['history']))

    def test_corrupt_or_redirected_records_fail_closed(self):
        self.seed({'active': entry()})
        folder = self.path.with_suffix('.records')
        folder.symlink_to(self.fixture.repo)
        with self.assertRaises(v.Conflict):
            self.add('another')
        folder.unlink()
        self.add('another')
        record = next(folder.glob('*.json'))
        record.write_text('{}')
        with self.assertRaises(v.Conflict):
            self.read()
        with self.assertRaises(v.Conflict):
            self.add('duplicate', 10)

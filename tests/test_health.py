"""Safety gates on real hooks, registrations and handoffs in disposable projects."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import test_vibestack

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills/vibeon/scripts'))
import activation
import lanes
import recovery
import vibestack as v
import workflow as w
import workflow_health as h
from pilot_fixture import allow, select


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.f = test_vibestack.VibestackTests()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.root = str(self.f.repo.resolve())
        self.main = 'main-1'
        self.version = 0
        self.receipt = v.install(self.root,self.main,'worker-1','local')
        v.set_session(self.root,self.main,'build','Assigned work')
        self.path = self.f.common/'vibestack/commitments/main-1.json'

    def op(self, action='add', task_id='task1', **kw):
        if action == 'add':
            kw.update(objective='Verify item', authority='User request')
        out = w.mutate(self.root,self.main,self.version,dict(action=action,task_id=task_id,**kw))
        self.version = out['version']
        return out

    def prompt(self):
        return activation.hook(dict(hook_event_name='UserPromptSubmit',session_id=self.main,
                                    cwd=self.root,prompt='Continue'), self.root,self.root)

    def test_probe_and_automatic_holds_are_scoped(self):
        self.assertEqual('ready',h.health(self.root,self.main,probe=True)['status'])
        self.assertFalse(self.path.exists())
        self.assertEqual('hold',h.health(self.root,self.main,expected='a'*64)['status'])
        self.assertEqual('hold',h.health(self.root,self.main,'missing')['status'])
        self.op()
        before = self.path.read_bytes()
        with patch.object(h,'probe_directory',side_effect=PermissionError('Denied')):
            with self.assertRaises(PermissionError):
                self.op('route',route='main',reason='One readback')
        self.assertEqual(before,self.path.read_bytes())
        self.path.write_text('broken')
        self.assertIn('health hold',str(self.prompt()))
        self.assertIn('health hold',recovery.context(self.root,self.main))
        self.assertEqual('broken',self.path.read_text())
        v.set_session(self.root,self.main,'off',None)
        self.assertEqual({},self.prompt())

    def test_registration_failure_keeps_checkpoint_until_repaired(self):
        self.op()
        prior = select(self.root)
        with patch.object(w.task_store,'commit',side_effect=OSError('full')):
            with self.assertRaises(OSError):
                self.op(task_id='second')
        session = v.status(self.root,self.main)['session']
        self.assertEqual(prior,session['checkpoint'])
        self.assertEqual('full',session['registration_failure']['error'])
        self.assertEqual('Assigned work',session['registration_failure']['scope'])
        self.assertIn('Retry registration for second',str(self.prompt()))
        self.assertEqual('health_hold', recovery.resume_next(self.root,self.main)['action'])
        with self.assertRaises(v.Conflict):
            self.op('route',route='main',reason='Continue before recovery')
        self.op(task_id='second')
        self.assertNotIn('registration_failure',v.status(self.root,self.main)['session'])
        self.assertEqual('ready',h.health(self.root,self.main)['status'])
        self.assertEqual(2,len(w.read(self.root,self.main)['tasks']))

    def test_scheduled_and_documentation_gaps_visible_without_dispatch(self):
        self.op(requirements=dict(destination='Site',format='csv',delivery_date='2026-10-24'))
        self.op('document',document_id='guide',state='needed',next_action='Update',evidence=['Change'])
        result=h.health(self.root,self.main)
        self.assertEqual(['task1'],result['scheduled_unverified'])
        self.assertEqual(['task1'],result['pending_documents'])
        self.assertIn('Verify destination',str(self.prompt()))
        self.op('outcome',evidence=['Site receipt'],outcome_check=dict(surface='Verify item',basis='direct',
                coverage='full',verdict='yes',observed='Read back file',
                readback=dict(surface='Verify item',source='Site listing',
                              facts=dict(destination='Site',format='csv',delivery_date='2026-10-24'))))
        self.assertFalse(h.health(self.root,self.main)['scheduled_unverified'])
        self.assertFalse(h.health(self.root,self.main)['grants_authority'])

    def test_unenrolled_target_refused_before_assignment(self):
        self.op()
        v.set_executor(self.root,'fixture-model','high')
        allow(self.root)
        select(self.root)
        self.op('route',route='executor',reason='Existing state',benefit='shared_state',evidence=['Test context'])
        other=Path(self.root).parent/'linked'
        self.f.git('worktree','add','-q','-b','other',str(other))
        with self.assertRaisesRegex(v.Conflict,'checkout'):
            self.op('assign',packet_id='packet',worktree=str(other))
        v.install(str(other),self.main,'worker-1','local')
        self.op('assign',packet_id='packet',worktree=str(other))
        v.uninstall(str(other))
        with self.assertRaises(v.Conflict):
            w.dispatch_check(self.root,self.main,'task1','packet')

    def test_claim_and_stop(self):
        lanes.configure(self.root,dict(schema_version=1,lanes={
            'one':dict(main_thread=self.main,executor_thread='worker-1',host='local',executor=None),
            'two':dict(main_thread='main-2',executor_thread='worker-2',host='local',executor=None)}))
        self.op()
        self.assertEqual('hold',h.health(self.root,self.main,'task1',write=True)['status'])
        lanes.claim(self.root,self.main,'task1')
        self.assertEqual('ready',h.health(self.root,self.main,'task1',write=True)['status'])
        select(self.root)
        v.set_session(self.root,self.main,'off',None)
        with self.assertRaises(v.Conflict):
            self.op('route',route='main',reason='Do not resume')

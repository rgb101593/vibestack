"""Isolated lifecycle boundaries; no production sessions or network calls."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
import test_vibestack
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills/vibeon/scripts'))
import adoption as a
import activation
import recovery
import vibestack as v
import workflow as w

class AdoptionTests(unittest.TestCase):
    def setUp(self):
        self.f = test_vibestack.VibestackTests(); self.f.setUp()
        self.root = str(self.f.repo)
        v.install(self.root, 'main-1', 'worker-1', 'local')
    def tearDown(self): self.f.tearDown()
    def prompt(self, session='main-1'):
        return activation.hook({'hook_event_name':'UserPromptSubmit','cwd':self.root,
                                'session_id':session,'prompt':'Continue the current fix'}, self.root, self.root)
    def ack(self):
        data = a.inspect(self.root, 'main-1')
        return a.acknowledge(self.root, 'main-1', data['token'], 'Reconciled actual user request')
    def test_active_turn_and_off_are_distinct(self):
        self.assertEqual({}, self.prompt())
        v.set_session(self.root, 'main-1', 'plan', 'Current task')
        self.assertIn('active-turn reconciliation', str(self.prompt()))
        self.assertEqual('reconciliation_required', a.inspect(self.root,'main-1')['state'])
        self.ack()
        self.assertEqual('acknowledged', a.inspect(self.root,'main-1')['state'])
        self.assertEqual({}, self.prompt('unknown'))
        v.set_session(self.root, 'main-1', 'off', None)
        self.assertEqual({}, self.prompt())
    def test_switch_invalidates_receipt_without_losing_owed_work(self):
        v.set_session(self.root, 'main-1', 'build', 'Fix one')
        w.mutate(self.root,'main-1',0,{'action':'add','task_id':'one','objective':'Fix one','authority':'user turn'})
        old=self.ack()
        v.set_session(self.root,'main-1','plan','Discuss second','errand')
        now=a.inspect(self.root,'main-1')
        self.assertEqual('reconciliation_required',now['state'])
        self.assertEqual(1,now['commitments']['pending_count'])
        with self.assertRaises(v.Conflict): a.acknowledge(self.root,'main-1',old['token'],'stale')
    def test_resume_and_compaction_preserve_ready_report(self):
        v.set_session(self.root,'main-1','build','Fix one')
        task={'task_id':'one','objective':'Fix one','phase':'ready_to_report',
              'completed':['fix tested'],'next_action':'Report result','evidence':['test receipt'],'executor':None}
        recovery.save(self.root,'main-1',task,0)
        before=v.status(self.root,'main-1')['session']
        for source in ('startup','resume','compact'):
            result=recovery.hook({'hook_event_name':'SessionStart','source':source,'cwd':self.root,'session_id':'main-1'})
            self.assertIn('final report is pending',str(result))
            self.assertIn('adoption.py inspect',str(result))
            self.assertEqual(before,v.status(self.root,'main-1')['session'])
        script=Path(a.__file__)
        result=subprocess.run([sys.executable,str(script),'inspect','--project',self.root,'--session','main-1'],capture_output=True,text=True,check=True)
        self.assertEqual('ready_to_report',json.loads(result.stdout)['snapshot']['state']['checkpoint']['phase'])
    def test_upgrade_requires_new_acknowledgement(self):
        self.ack()
        source=Path(v.__file__).resolve().parents[1]
        original=v.package_files; files=original(source);files['references/new-version.md']=b'new'
        with patch.object(v,'package_files',side_effect=lambda p:files if p==source else original(p)):
            v.upgrade(self.root)
        result=a.inspect(self.root,'main-1')
        self.assertNotEqual(result['installed_release'],result['acknowledged_release'])
        self.assertEqual('reconciliation_required',result['state'])
    def test_linked_copy_does_not_reuse_old_acknowledgement(self):
        self.ack(); linked=self.f.second();v.install(str(linked),'main-1','worker-1','local')
        self.assertEqual('reconciliation_required',a.inspect(str(linked),'main-1')['state'])
    def test_receipt_parent_symlink_rejected(self):
        (self.f.repo/'.git/vibestack/adoption').symlink_to(self.f.repo)
        with self.assertRaises(v.Conflict): self.ack()
    def test_issue_resolution_blocks_premature_completion(self):
        version=0
        def update(**op):
            nonlocal version
            result=w.mutate(self.root,'main-1',version,{'task_id':'bug',**op});version=result['version']
        update(action='add',objective='Fix regression',authority='user request')
        update(action='route',route='main_tiny', targets=1,reason='one-line fix')
        update(action='document',document_id='docs',state='not_needed',next_action='none',evidence=['no documented behavior change'])
        update(action='issue',url='https://github.com/example/repo/issues/1',state='open',evidence=['issue created'])
        with self.assertRaises(v.Conflict):update(action='state',state='done',evidence=['tests pass'])
        update(action='issue',url='https://github.com/example/repo/issues/1',state='resolved',resolution='Fixed and all acceptance checks met',evidence=['issue readback closed with fix and test receipt'])
        update(action='state',state='done',evidence=['accepted'],outcome_check={
            'surface':'Fix regression', 'readback': {'surface': 'Fix regression', 'source': 'Main fixture view'},'basis':'direct','coverage':'full','verdict':'yes',
            'observed':'The affected operation now returns the expected fixture result'})

    def test_worker_current_registration_precedes_stale_checkpoint(self):
        v.set_session(self.root,'main-1','build','Current task')
        v.set_session(self.root,'worker-1','build','Old task')
        v.set_executor(self.root,'gpt-6.1-terra','ultra')
        recovery.save(self.root,'worker-1',{'task_id':'old','objective':'Old task','phase':'in_progress',
                      'completed':[],'next_action':'Old work','evidence':[],'executor':None},0)
        w.mutate(self.root,'main-1',0,{'action':'add','task_id':'current','objective':'Current task','authority':'current user request'})
        w.mutate(self.root,'main-1',1,{'action':'route','task_id':'current','route':'executor','benefit':'shared_state','evidence':['Prior fixture run in paired chat'],'reason':'bounded work'})
        from pilot_fixture import allow, select
        allow(self.root)
        select(self.root, 'current')
        w.mutate(self.root,'main-1',2,{'action':'assign','task_id':'current','packet_id':'p-current','worktree':self.root})
        result=a.inspect(self.root,'worker-1')
        self.assertEqual('old',result['snapshot']['state']['checkpoint']['task_id'])
        self.assertEqual('current',result['snapshot']['registered_assignments'][0]['task_id'])
        self.assertIn('takes precedence',result['assignment_rule'])
        self.assertIn('takes precedence',recovery.context(self.root,'worker-1'))

if __name__=='__main__': unittest.main()

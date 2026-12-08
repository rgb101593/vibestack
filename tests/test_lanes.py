"""Two existing chat pairs over shared code; synthetic identities and no chat calls."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_vibestack

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'
sys.path.insert(0, str(SCRIPTS))
import lanes
import provision
import recovery
import vibestack as v


class LaneTests(unittest.TestCase):
    def setUp(self):
        self.f = test_vibestack.VibestackTests();self.f.setUp();self.repo = str(self.f.repo)
        self.f.install(main='main-server', executor='exec-server')
        self.registry = {'schema_version': 1, 'lanes': {
            'server': {'main_thread': 'main-server', 'executor_thread': 'exec-server', 'host': 'local', 'executor': None},
            'bugs': {'main_thread': 'main-bugs', 'executor_thread': 'exec-bugs', 'host': 'local', 'executor': None}}}
        lanes.configure(self.repo, self.registry)

    def tearDown(self): self.f.tearDown()

    def build(self, session):
        v.set_session(self.repo, session, 'build', 'Approved test scope', 'project')

    def test_dispatch_preference_is_explicit_revocable_and_bound_to_the_pair(self):
        self.assertEqual(v.status(self.repo, 'main-server')['dispatch_preference'], {'policy': 'ask'})
        v.set_dispatch_preference(self.repo, 'main-server', 'standing', 'User instruction for this pair')
        self.assertEqual(v.status(self.repo, 'main-server')['dispatch_preference']['policy'], 'standing')
        self.assertEqual(v.status(self.repo, 'main-bugs')['dispatch_preference']['policy'], 'ask')
        self.assertEqual(v.status(self.repo, 'main-server')['session']['mode'], 'off')
        with self.assertRaises(v.Conflict):
            v.set_dispatch_preference(self.repo, 'exec-server', 'standing', 'Worker request')
        _, common, _ = v.identify(self.repo)
        other_pair = dict(v.pair_for(common, 'main-server'), executor_thread='other')
        self.assertEqual(v.dispatch_preference(common, other_pair), {'policy': 'ask'})
        v.set_dispatch_preference(self.repo, 'main-server', 'ask', 'User revoked standing permission')
        self.assertEqual(v.status(self.repo, 'main-server')['dispatch_preference']['policy'], 'ask')

    def test_identity_selects_own_pair_unknown_never_defaults(self):
        for session, lane, worker in [('main-server','server','exec-server'),('main-bugs','bugs','exec-bugs'),('exec-bugs','bugs','exec-bugs')]:
            s=v.status(self.repo,session);self.assertEqual(s['lane'],lane);self.assertEqual(s['pair']['executor_thread'],worker)
        for session in (None,'unknown'):
            s=v.status(self.repo,session);self.assertIsNone(s['pair']);self.assertEqual(s['pairing_state'],'lane_required')
        for session in ('exec-bugs','unknown'):
            with self.assertRaises(v.Conflict):v.set_session(self.repo,session,'build','No')

    def test_model_mode_and_checkpoint_are_separate(self):
        v.set_executor(self.repo,'gpt-6.1-terra','ultra','main-server')
        v.set_executor(self.repo,'gpt-6.1-sol','high','main-bugs')
        self.build('main-server');v.set_session(self.repo,'main-bugs','plan','Bug question','errand')
        task={'task_id':'setup','objective':'Server task','phase':'in_progress','completed':[],'next_action':'Check server','evidence':[],'executor':None}
        recovery.save(self.repo,'main-server',task,0)
        self.assertEqual(v.status(self.repo,'main-server')['executor']['model'],'gpt-6.1-terra')
        bug=v.status(self.repo,'main-bugs');self.assertEqual(bug['executor']['model'],'gpt-6.1-sol');self.assertEqual(bug['session']['work_style'],'unified')
        self.assertNotIn('Server task',recovery.context(self.repo,'main-bugs'))
        with self.assertRaises(v.Conflict):v.set_executor(self.repo,'gpt-6.1-terra','ultra')
        with self.assertRaises(v.Conflict):v.set_executor(self.repo,'gpt-6.1-terra','ultra','exec-bugs')

    def test_registry_refuses_overlapping_identities_and_replacement(self):
        before=(self.f.common/'vibestack/lanes.json').read_bytes()
        for key,value in [('executor_thread','exec-server'),('main_thread','exec-server')]:
            bad=copy.deepcopy(self.registry);bad['lanes']['bugs'][key]=value
            with self.assertRaises(v.Conflict):lanes.configure(self.repo,bad)
        bad=copy.deepcopy(self.registry);bad['lanes']['server']['executor_thread']='other'
        with self.assertRaises(v.Conflict):lanes.configure(self.repo,bad)
        self.assertEqual((self.f.common/'vibestack/lanes.json').read_bytes(),before)

    def test_project_claim_is_shared_across_worktrees_and_survives_off(self):
        second=self.f.second();self.f.call('install','--main-thread','main-server',project=second)
        self.build('main-server');self.build('main-bugs')
        first=lanes.claim(self.repo,'main-server','server-task');token=first['claim']['token']
        self.assertTrue(lanes.claim(self.repo,'main-server','server-task')['may_write'])
        self.assertFalse(lanes.claim(str(second),'main-bugs','bug-task')['may_write'])
        v.set_session(self.repo,'main-server','off',None)
        self.assertFalse(lanes.claim(self.repo,'main-bugs','bug-task')['may_write'])
        with self.assertRaises(v.Conflict):lanes.release(self.repo,'main-bugs',token,'Wrong owner')
        lanes.release(self.repo,'main-server',token,'Existing worker reconciled; no writer in flight')
        self.assertTrue(lanes.claim(self.repo,'main-bugs','bug-task')['may_write'])

    def test_worker_can_only_check_its_own_active_claim(self):
        self.build('main-server');c=lanes.claim(self.repo,'main-server','task');token=c['claim']['token']
        self.assertTrue(lanes.check(self.repo,'exec-server',token,'task')['may_write'])
        for session in ('main-bugs','exec-bugs','unknown'):
            self.assertFalse(lanes.check(self.repo,session,token,'task')['may_write'])
        lanes.release(self.repo,'main-server',token,'Worker stopped and evidence reviewed')
        self.assertFalse(lanes.check(self.repo,'exec-server',token,'task')['may_write'])

    def test_concurrent_lanes_obtain_only_one_write_slot(self):
        for main in ('main-server','main-bugs'):self.build(main)
        commands=[[sys.executable,'-B',str(SCRIPTS/'lanes.py'),'claim','--project',self.repo,'--session',main,'--task',main] for main in ('main-server','main-bugs')]
        procs=[subprocess.Popen(c,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for c in commands]
        results=[]
        for p in procs:
            out,err=p.communicate(timeout=15);self.assertEqual(p.returncode,0,err);results.append(json.loads(out))
        self.assertEqual(sum(r['may_write'] for r in results),1)

    def test_creation_in_unpaired_lane_preserves_other_pair(self):
        # Build a fresh configured unpaired second lane, before its registration.
        path=self.f.common/'vibestack/lanes.json';path.unlink()
        config=copy.deepcopy(self.registry);config['lanes']['bugs']['executor_thread']=None
        lanes.configure(self.repo,config);self.build('main-bugs');v.set_executor(self.repo,'gpt-6.1-terra','ultra','main-bugs')
        a=provision.prepare(self.repo,'main-bugs','Explicit new chat request')['attempt']
        receipt={'thread_id':'exec-server','host':'local','cwd':self.repo,'evidence':'Synthetic observation'}
        before=(self.f.common/'vibestack/lanes/bugs/executor-setup.json').read_bytes()
        with self.assertRaises(v.Conflict):provision.observe(self.repo,'main-bugs',a['attempt_id'],receipt)
        self.assertEqual((self.f.common/'vibestack/lanes/bugs/executor-setup.json').read_bytes(),before)
        receipt['thread_id']='new-bug-worker';provision.observe(self.repo,'main-bugs',a['attempt_id'],receipt)
        self.assertEqual(v.status(self.repo,'main-bugs')['pair']['executor_thread'],'new-bug-worker')
        self.assertEqual(v.status(self.repo,'main-server')['pair']['executor_thread'],'exec-server')
        self.assertFalse((self.f.common/'vibestack/executor-setup.json').exists())

    def test_evaluation_requires_its_lane_and_pending_setup_blocks_migration(self):
        row={'run_id':'lane-test','case_id':'LANE-01','recorded_at':'2026-11-11T12:00:00Z','candidate':{'vibestack_digest':'a'*64,'project_revision':self.f.git('rev-parse','HEAD'),'worktree':self.repo},'mode':'off','work_style':'project','expected':'separate','observed':'separate','result':'pass','evidence':['synthetic fixture'],'models':{},'metrics':{},'follow_up':None}
        p=self.f.base/'eval.json';p.write_text(json.dumps(row))
        with self.assertRaises(v.Conflict):v.record(self.repo,str(p))
        row['lane']='bugs';p.write_text(json.dumps(row));v.record(self.repo,str(p))
        (self.f.common/'vibestack/lanes.json').unlink()
        (self.f.common/'vibestack/executor-setup.json').write_text('{}')
        with self.assertRaises(v.Conflict):lanes.configure(self.repo,self.registry)


if __name__=='__main__':unittest.main()

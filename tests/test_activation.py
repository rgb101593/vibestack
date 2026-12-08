"""Prompt recognition without activation or mutation of live sessions."""
import json
import subprocess
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import test_vibestack
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/vibeon/scripts'))
import activation as a
import vibestack as v

class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.f=test_vibestack.VibestackTests();self.f.setUp();self.root=self.f.repo
        v.install(str(self.root),'main-1',None,'local')
    def tearDown(self):self.f.tearDown()
    def hook(self,prompt,session='main-1',**extra):
        return a.hook({'hook_event_name':'UserPromptSubmit','cwd':str(self.root),'session_id':session,'prompt':prompt,**extra},str(self.root),str(self.root))
    def test_explicit_only_and_no_state_write(self):
        for prompt in ['/vibeon','/vibeon errand','/vibeon project Fix heading','$vibeon Fix heading','$vibeon errand Fix heading','/vibeoff']:
            self.assertIn('Main owns first-activation setup',str(self.hook(prompt)))
        for prompt in ['hello','Explain /vibeon','`/vibeon errand`','> /vibeon','/vibeonward']:
            self.assertEqual({},self.hook(prompt))
        self.assertEqual('off',v.status(str(self.root),'main-1')['session']['mode'])
        self.assertEqual({},self.hook('/vibeon',agent_id='child'))
    def test_common_hook_routes_enrolled_linked_copy_only(self):
        linked=self.root.parent/'activation-linked'
        subprocess.run(['git','-C',str(self.root),'worktree','add','-qb','activation-linked',str(linked)],check=True,capture_output=True)
        self.assertIn('working-copy enrollment gap',str(self.hook('/vibeon',cwd=str(linked))))
        v.install(str(linked),'main-1',None,'local')
        self.assertIn(str(linked),str(self.hook('/vibeon',cwd=str(linked))))

    def test_unknown_does_not_select_main(self):
        self.assertIn('not the registered Main',str(self.hook('/vibeon','other')))
        self.assertEqual({},self.hook('/vibeon',cwd='/tmp'))
    def test_foreign_hooks_preserved_and_removal_guard(self):
        path=self.root/'.codex/hooks.json';path.parent.mkdir();original={'hooks':{'Stop':[{'hooks':[{'type':'command','command':'true'}]}]}}
        path.write_text(json.dumps(original));a.configure(str(self.root),str(self.root),'install')
        with self.assertRaises(v.Conflict):v.uninstall(str(self.root))
        a.configure(str(self.root),str(self.root),'remove')
        self.assertEqual(original,json.loads(path.read_text()))
    def test_upgrade_preserves_choices_and_checkpoint_state(self):
        v.set_executor(str(self.root),'gpt-6.1-terra','ultra')
        v.set_session(str(self.root),'main-1','plan',None,'errand')
        before=v.status(str(self.root),'main-1')
        files=v.package_files(Path(v.__file__).resolve().parents[1]);files['references/test-only.txt']=b'test'
        original=v.package_files
        with patch.object(v,'package_files',side_effect=lambda p: files if p==Path(v.__file__).resolve().parents[1] else original(p)):
            v.upgrade(str(self.root))
        after=v.status(str(self.root),'main-1')
        for key in ['pair','executor','session','documentation']:self.assertEqual(before[key],after[key])
        self.assertTrue(after['installed'])

if __name__=='__main__':unittest.main()

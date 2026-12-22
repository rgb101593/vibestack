"""Route existing chat folders without moving chats or changing application files."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_vibestack

SCRIPTS=Path(__file__).resolve().parents[1]/'skills/vibeon/scripts'
sys.path.insert(0,str(SCRIPTS))
import launcher
import recovery
import activation
import vibestack as v


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.f=test_vibestack.VibestackTests();self.f.setUp();self.f.install()
        self.target=str(self.f.repo);self.source=self.f.base/'old folder';self.source.mkdir()
        subprocess.run(['git','-C',str(self.source),'init','-q'],check=True)
        (self.source/'AGENTS.md').write_text('Original instructions without newline')
        (self.source/'old.txt').write_text('Retired application; preserve')
        self.original_exclude=(self.source/'.git/info/exclude').read_bytes()

    def tearDown(self):self.f.tearDown()

    def install(self):return launcher.configure(self.target,str(self.source),'install')
    def remove(self):return launcher.configure(self.target,str(self.source),'remove')

    def test_unborn_launcher_install_remove_preserves_original_and_later_edits(self):
        self.install();self.assertTrue((self.source/'.agents/skills/vibeon').is_symlink())
        self.assertEqual(self.install()['result'],'already_installed')
        with (self.source/'AGENTS.md').open('a') as f:f.write('Later user instruction\n')
        self.remove()
        self.assertEqual((self.source/'AGENTS.md').read_text(),'Original instructions without newline\nLater user instruction\n')
        self.assertEqual((self.source/'.git/info/exclude').read_bytes(),self.original_exclude)
        self.assertFalse((self.source/'.codex/hooks.json').exists())
        self.assertEqual((self.source/'old.txt').read_text(),'Retired application; preserve')

    def test_foreign_hooks_preserved_and_target_cannot_be_removed_first(self):
        path=self.source/'.codex/hooks.json';path.parent.mkdir();foreign={'hooks':{'SessionStart':[{'matcher':'other','hooks':[{'type':'command','command':'true'}]}]}}
        path.write_text(json.dumps(foreign));self.install()
        self.f.call('uninstall',okay=False)
        self.remove();self.assertEqual(json.loads(path.read_text()),foreign)
        self.f.call('uninstall')

    def test_modified_launcher_refuses_removal(self):
        self.install();p=self.source/'AGENTS.md';p.write_text(p.read_text().replace('Vibestack is OFF','Vibestack is ON'))
        before=p.read_bytes()
        with self.assertRaises(v.Conflict):self.remove()
        self.assertEqual(p.read_bytes(),before);self.assertTrue((self.source/'.agents/skills/vibeon').is_symlink())

    def test_foreign_link_and_symlink_parent_refuse_before_writes(self):
        link=self.source/'.agents/skills/vibeon';link.mkdir(parents=True)
        with self.assertRaises(v.Conflict):self.install()
        link.rmdir();outside=self.f.base/'outside';outside.mkdir();(self.source/'.codex').symlink_to(outside)
        with self.assertRaises(v.Conflict):self.install()
        self.assertEqual((self.source/'AGENTS.md').read_text(),'Original instructions without newline')

    def test_failed_install_restores_touched_files(self):
        original=v.atomic_write
        def fail_receipt(path,data,*args,**kw):
            if path.parent.name=='launchers':raise OSError('Injected failure')
            return original(path,data,*args,**kw)
        with patch.object(v,'atomic_write',side_effect=fail_receipt):
            with self.assertRaises(OSError):self.install()
        self.assertEqual((self.source/'AGENTS.md').read_text(),'Original instructions without newline')
        self.assertEqual((self.source/'.git/info/exclude').read_bytes(),self.original_exclude)
        self.assertFalse((self.source/'.agents/skills/vibeon').exists())

    def test_hook_override_is_bounded_to_the_reviewed_launcher(self):
        self.install();v.set_session(self.target,'main-1','plan','Current active project')
        payload={'hook_event_name':'SessionStart','source':'compact','cwd':str(self.source),'session_id':'main-1'}
        # The fixture starts with a minimal package. A helper from a different
        # release must hold until this target is upgraded to the running package.
        self.assertIn('health hold',str(recovery.hook(payload,self.target,str(self.source))))
        v.upgrade(self.target)
        value=recovery.hook(payload,self.target,str(self.source))
        context=value['hookSpecificOutput']['additionalContext'];self.assertIn(self.target,context);self.assertIn('Current active project',context)
        self.assertEqual(recovery.hook({**payload,'cwd':self.target},self.target,str(self.source)),{})
        self.assertEqual(recovery.hook(payload,self.target,None),{})
        self.assertEqual(recovery.hook({**payload,'session_id':'other'},self.target,str(self.source)),{})
        v.set_session(self.target,'main-1','off',None);self.assertEqual(recovery.hook(payload,self.target,str(self.source)),{})

    def test_non_repository_coordination_folder_roundtrip(self):
        source=self.f.base/'coordination folder';source.mkdir()
        (source/'AGENTS.md').write_text('Select the existing source repository.\n')
        (source/'notes.md').write_text('Unfinished user notes')
        exclude=(self.f.repo/'.git/info/exclude').read_bytes()
        launcher.configure(self.target,str(source),'install')
        self.assertFalse((source/'.git').exists())
        self.assertEqual(exclude,(self.f.repo/'.git/info/exclude').read_bytes())
        self.assertEqual('already_installed',launcher.configure(self.target,str(source),'install')['result'])
        activation.configure(self.target,str(source),'install')
        output=activation.hook({'hook_event_name':'UserPromptSubmit','cwd':str(source),'session_id':'main-1','prompt':'/vibeon'},self.target,str(source))
        self.assertIn(self.target,str(output))
        self.assertEqual('off',v.status(self.target,'main-1')['session']['mode'])
        with self.assertRaises(v.Conflict):launcher.configure(self.target,str(source),'remove')
        activation.configure(self.target,str(source),'remove')
        launcher.configure(self.target,str(source),'remove')
        self.assertEqual('Select the existing source repository.\n',(source/'AGENTS.md').read_text())
        self.assertEqual('Unfinished user notes',(source/'notes.md').read_text())
        self.assertFalse((source/'.git').exists())

    def test_nested_repository_folder_not_treated_as_coordination(self):
        nested=self.source/'nested';nested.mkdir()
        with self.assertRaises(v.Conflict):launcher.configure(self.target,str(nested),'install')
        self.assertFalse((nested/'AGENTS.md').exists())


if __name__=='__main__':unittest.main()

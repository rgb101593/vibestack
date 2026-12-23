import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1]/"install.py"


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()/"target repo"
        self.root.mkdir()
        self.home = self.root.parent/"home"
        self.home.mkdir()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.home), CODEX_THREAD_ID="test-main",
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.git("init","-q")
        self.git("-c","user.name=Test","-c","user.email=test@example.invalid",
                 "commit","-qm","base","--allow-empty")

    def git(self,*args):
        subprocess.run(["git",*args],env=self.env,cwd=self.root,check=True)

    def setup_project(self,*args,ok=True):
        r = subprocess.run([sys.executable,"-I","-B",str(SCRIPT),*args],env=self.env,
                           cwd=self.root,stdin=subprocess.DEVNULL,text=True,capture_output=True)
        self.assertEqual(r.returncode==0,ok,r.stderr+r.stdout)
        return r.stdout

    def test_install_and_repeat_preserves_project(self):
        agents=self.root/"AGENTS.md"
        agents.write_text("Existing instructions")
        hooks=self.root/".codex/hooks.json"
        hooks.parent.mkdir()
        hooks.write_text('{"hooks":{"SessionStart":[{"hooks":[{"type":"command","command":"true"}]}]}}')
        run=lambda:self.setup_project("--yes","--hooks","both")
        self.assertIn("Self-test passed",run())
        before=(agents.read_bytes(),hooks.read_bytes())
        self.assertIn("Existing instructions",agents.read_text())
        self.assertIn("true",hooks.read_text())
        self.assertIn("activation.py",hooks.read_text())
        self.assertIn("recovery.py",hooks.read_text())
        self.assertIn("Mode off",run())
        self.setup_project("--yes","--hooks","both","--main-thread","other",ok=False)
        self.assertEqual(before,(agents.read_bytes(),hooks.read_bytes()))

    def test_missing_choices_and_invalid_hooks_do_not_install(self):
        self.setup_project("--yes",ok=False)
        self.env.pop("CODEX_THREAD_ID")
        self.setup_project("--yes","--hooks","both",ok=False)
        (self.root/".codex").mkdir()
        (self.root/".codex/hooks.json").write_text('{"hooks":[]}')
        self.setup_project("--yes","--hooks","both","--main-thread","explicit",ok=False)
        self.assertFalse((self.root/"AGENTS.md").exists())

    def test_skill_only_then_add_recovery(self):
        self.setup_project("--yes","--hooks","none")
        self.assertFalse((self.root/".codex/hooks.json").exists())
        self.setup_project("--yes","--hooks","recovery")
        self.assertIn("recovery.py",(self.root/".codex/hooks.json").read_text())
        self.assertNotIn("activation.py",(self.root/".codex/hooks.json").read_text())

    def test_nested_path_rejected(self):
        (self.root/"child").mkdir()
        self.setup_project("--project","child","--yes","--hooks","both",ok=False)
        self.assertFalse((self.root/"AGENTS.md").exists())

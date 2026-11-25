import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


script = Path(__file__).resolve().parents[1] / '.github/company-docs/ci_change_request.py'
spec = importlib.util.spec_from_file_location('documentation_ci', script)
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


class DocumentationCITests(unittest.TestCase):
    def test_fork_produces_its_own_artifact_and_only_mapped_repo_can_open_an_issue(self):
        upstream = json.loads((script.parents[2] / '.company-docs.json').read_text())['source_repository']
        with tempfile.TemporaryDirectory() as temp:
            event = Path(temp) / 'event.json'
            output = Path(temp) / 'impact.json'
            event.write_text(json.dumps({'after': 'a' * 40, 'before': 'b' * 40}))
            for repository, persist in [('reader/fork', False), (upstream, True)]:
                with self.subTest(repo=repository), patch.dict(os.environ, GITHUB_REPOSITORY=repository, GITHUB_TOKEN='fixture'), \
                     patch.object(sys, 'argv', ['ci', '--event', str(event), '--event-name', 'push', '--output', str(output), '--persist']), \
                     patch.object(ci.subprocess, 'check_output', return_value='skills/vibeon/SKILL.md\n'), \
                     patch.object(ci, 'persist_issue', return_value=('https://example.invalid/issue/1', True)) as issue:
                    ci.main()
                    record = json.loads(output.read_text())
                    self.assertEqual(record['source_repository'], repository)
                    self.assertEqual(record['status'], 'pending')
                    self.assertEqual(issue.called, persist)

"""Exercise Main's actual claim and continuation entry points in an isolated repo."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_vibestack
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/vibeon/scripts'))
import activation
from pilot_fixture import allow, select
import recovery
import vibestack as v
import workflow as w

SCRIPTS = Path(w.__file__).parent
SURFACE = 'Published chart, two sites, weeks 1–4'


class OutcomeResumeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_vibestack.VibestackTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.root = str(self.fixture.repo.resolve())
        v.install(self.root, 'main-1', 'worker-1', 'local')
        v.set_session(self.root, 'main-1', 'build', 'Inspect the chart')
        self.version = 0

    def op(self, action, task_id='chart', **fields):
        result = w.mutate(self.root, 'main-1', self.version, dict(action=action, task_id=task_id, **fields))
        self.version = result['version']

    def start(self, kind='deliver'):
        self.op('add', objective='Verify all eight data points', outcome_surface=SURFACE,
                authority='User turn 1', request_kind=kind)
        self.op('route', route='main_decision', reason='Decide whether the requested chart can be used',
                why_no_batch='All counts already verified; only the release judgment remains')
        self.op('document', document_id='docs', state='not_needed', next_action='None', evidence=['Inspection only'])

    def observe(self, **fields):
        check = dict(surface=SURFACE, readback={'surface': fields.get('surface', SURFACE), 'source': 'Chart reader'}, observed='All eight points are visible', verdict='yes', basis='direct', coverage='full')
        self.op('outcome', outcome_check={**check, **fields}, evidence=['Chart snapshot, revision 42'])

    def claim(self, claim):
        return subprocess.run([sys.executable, '-B', str(SCRIPTS/'workflow.py'), 'pre-report', '--project', self.root,
                               '--session', 'main-1', '--task', 'chart', '--claim', claim], capture_output=True, text=True)

    def test_wrong_client_and_contradictory_claims_stay_partial(self):
        self.start()
        self.op('requirements', requirements={'client':'Team','account':'QA'}, evidence=['Client request'])
        check = dict(surface=SURFACE, basis='direct', coverage='full', verdict='yes',
                     observed='Read in Desktop only. No team client check.')
        with self.assertRaisesRegex(v.Conflict, 'readback'):
            self.op('outcome', outcome_check=check, evidence=['Desktop log'])
        for client, account, message in [('Desktop','QA','Looks good'), ('Team','Other','Ready'),
                                         ('Team','QA',check['observed'])]:
            self.observe(readback=dict(surface=SURFACE, source='Client log', facts=dict(client=client, account=account)),
                         observed=message)
            self.assertEqual('partial', w.pre_report(self.root, 'main-1','chart')['report_status'])
            self.assertNotEqual(0, self.claim('yes').returncode)
        self.observe(readback=dict(surface=SURFACE, source='Client log', facts=dict(client='Team', account='QA')))
        self.assertEqual(0, self.claim('yes').returncode)

    def test_complete_report_and_exact_destination(self):
        self.start()
        facts = dict(dates=['2026-11-01','2026-11-02'],layout=['Total','Subtotal'],zeroes=100,
                     subtotals=12, destination='Reader folder', format='xlsx', delivery_date='2026-11-03')
        self.op('requirements', requirements=facts, evidence=['Original request and last layout'])
        with self.assertRaises(v.Conflict):
            self.op('requirements', requirements=dict(facts, zeroes=0), evidence=['Weaker target'])
        for delta in [dict(zeroes=0, subtotals=0), dict(dates=['2026-11-02']), dict(layout=['Subtotal','Total']),
                      dict(destination='Local'),dict(format='pdf'),dict(delivery_date='2026-11-02')]:
            self.observe(readback=dict(surface=SURFACE, source='Reopened file', facts=dict(facts, **delta)))
            check = w.pre_report(self.root, 'main-1','chart')['outcome_check']
            self.assertEqual('partial', check['verdict'])
            self.assertEqual(set(delta), set(check['gaps']))
            with self.assertRaises(v.Conflict):
                self.op('state', state='done', evidence=['Totals agreed'])
        self.observe(readback=dict(surface=SURFACE, source='Reopened file', facts=facts))
        self.assertEqual(0,self.claim('yes').returncode)
        self.op('document', document_id='publication', state='needed', next_action='Publish', evidence=['Requested'])
        self.assertNotEqual(0,self.claim('yes').returncode)

    def test_claim_requires_requested_surface_and_full_coverage(self):
        self.start()
        self.assertNotEqual(0, self.claim('yes').returncode)
        for field in [dict(surface='Download directory'), dict(basis='supporting'), dict(coverage='partial')]:
            with self.subTest(field=field), self.assertRaises(v.Conflict):
                self.observe(**field)
        self.observe(verdict='unknown', surface='Download directory', basis='supporting', coverage='unknown',
                     observed='Eight exports arrived. Chart data has not been inspected.')
        self.assertNotEqual(0, self.claim('yes').returncode)
        with self.assertRaises(v.Conflict):
            self.op('state', state='done', evidence=['Exports exist'])
        self.observe()
        self.assertEqual(0, self.claim('yes').returncode)
        self.assertNotEqual(0, self.claim('done').returncode)
        self.op('state', state='done', evidence=['Read the chart'])
        self.assertEqual(0, self.claim('done').returncode)
        self.op('state', state='open', evidence=['Data changed, repeat the check'])
        self.assertNotEqual(0, self.claim('yes').returncode)

    def test_qualified_no_finishes_an_assessment_only(self):
        self.start('assess')
        with self.assertRaises(v.Conflict):
            self.observe(verdict='no', coverage='partial')
        self.observe(verdict='no', coverage='partial', observed='Site B week 3 is empty',
                     counterexample='One missing site-week disproves complete coverage')
        self.op('state', state='done', evidence=['Missing point reproduced in chart'])
        self.assertEqual(0, self.claim('done').returncode)
        self.assertNotEqual(0, self.claim('yes').returncode)

    def test_failed_delivery_and_legacy_unverified_completion(self):
        self.start()
        self.observe(verdict='no', observed='Chart contains seven of the eight requested points')
        with self.assertRaises(v.Conflict):
            self.op('state', state='done', evidence=['One point missing'])
        path = self.fixture.common / 'vibestack/commitments/main-1.json'
        ledger = w.read(self.root, 'main-1')
        task = ledger['tasks']['chart']
        for key in ('outcome_surface', 'request_kind', 'outcome_check'):
            del task[key]
        task['state'] = 'done'
        path.write_text(json.dumps(ledger))
        self.assertEqual(task['objective'], w.pre_report(self.root, 'main-1', 'chart')['requested_surface'])
        self.assertNotEqual(0, self.claim('done').returncode)
        self.observe(surface=task['objective'])
        self.assertEqual(0, self.claim('done').returncode)

    def test_side_question_recovers_only_current_packet_and_review_in_hook_budget(self):
        self.start()
        for i in range(9):
            self.op('add', task_id='a'+str(i), objective='Separate obligation', authority='Separate user request')
        self.op('route', route='executor',benefit='shared_state',evidence=['Prior fixture run in paired chat'], reason='Collect chart samples across sites')
        v.set_executor(self.root, 'gpt-6.1-terra', 'ultra')
        allow(self.root)
        select(self.root, 'chart')
        self.op('assign', packet_id='sample', worktree=self.root)
        checkpoint = dict(task_id='chart', objective='Inspect the chart', phase='waiting_executor',
                          completed=[], evidence=[], next_action='Inspect the published chart',
                          executor=dict(packet_id='sample', thread_id='worker-1', status='sent'))
        recovery.save(self.root, 'main-1', checkpoint, 1)
        payload = dict(hook_event_name='UserPromptSubmit', prompt='What does that field mean?',
                       session_id='main-1', cwd=self.root)

        def action(expected):
            before = w.read(self.root, 'main-1')
            output = activation.hook(payload, self.root, self.root)['hookSpecificOutput']['additionalContext'][:2000]
            self.assertIn(expected, output)
            self.assertIn('in this turn', output)
            self.assertEqual(before, w.read(self.root, 'main-1'))
            self.assertEqual('chart', recovery.resume_next(self.root, 'main-1')['task_id'])

        action('reconcile_delivery')
        self.op('packet_state', packet_id='sample', state='uncertain')
        action('reconcile_delivery')
        self.op('packet_state', packet_id='sample', state='sent', evidence=['Native delivery'])
        action('check_existing_worker')
        result = dict(task_id='chart', packet_id='sample', thread_id='worker-1', worktree=self.root,
                      candidate=w.candidate(self.root))
        self.version = w.verify_return(self.root, 'main-1', 'chart', self.version, result)['version']
        action('review_return')
        self.op('review', evidence=['Reviewed sample'])
        action('verify_requested_outcome')
        self.op('state', state='blocked', evidence=['User asked for a hold'], blocker_check={
            'task_id': 'chart', 'basis': 'explicit_hold', 'required_surface': 'User turn',
            'checked_surface': 'User turn', 'requirement': 'Latest instruction', 'observed': 'Pause now',
            'next_action': 'Wait for the user to resume'})
        action('blocked')
        v.set_session(self.root, 'main-1', 'build', 'Different scope')
        action('reconcile_current')
        v.set_session(self.root, 'main-1', 'off', None)
        self.assertEqual({'action':'none'}, recovery.resume_next(self.root, 'main-1'))
        self.assertEqual({}, activation.hook(payload, self.root, self.root))

    def test_blocker_claim_requires_this_task_and_required_surface(self):
        self.op('add', objective='Use the specialist', authority='User turn', blocker_surface='Desktop workspace')
        check = dict(task_id='chart', basis='direct', required_surface='Desktop workspace',
                     checked_surface='Desktop workspace', requirement='Assigned specialist in desktop',
                     observed='Workspace requires sign-in', next_action='Sign in to this workspace')
        for changed in [dict(task_id='another'), dict(checked_surface='CLI'), dict(basis='supporting'),
                        dict(required_surface='CLI', checked_surface='CLI')]:
            with self.assertRaises(v.Conflict):
                self.op('state', state='blocked', evidence=['Scoped receipt'], blocker_check={**check, **changed})
        self.assertNotEqual(0, self.claim('blocked').returncode)
        self.op('state', state='blocked', evidence=['Desktop sign-in receipt'], blocker_check=check)
        self.assertEqual(0, self.claim('blocked').returncode)
        self.op('state', state='open', evidence=['Access restored'])
        self.assertNotEqual(0, self.claim('blocked').returncode)

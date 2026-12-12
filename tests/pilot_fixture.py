"""Explicit test-only Main choices for disposable project fixtures."""
import recovery
import vibestack as v

TURN = '12345678-1111-4111-a111-111111111111'


def allow(root, main='main-1'):
    return v.set_dispatch_preference(root, main, 'standing', 'User chose routine work for this pair',
                                     user_turn=TURN, choice='routine_for_pair')


def select(root, task_id='task1', **options):
    prior = v.status(root, 'main-1')['session'].get('checkpoint', {})
    task = dict(task_id=task_id, objective='Verify ' + task_id, phase='in_progress',
                completed=[], next_action='Compare the requested rows', evidence=[], executor=None)
    return recovery.save(root, 'main-1', task, prior.get('version', 0), replace_task=True, **options)

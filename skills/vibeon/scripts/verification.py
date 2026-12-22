"""Compare Main's direct readback with requirements bound to the request."""
from datetime import date
import re

import vibestack as v

CLIENT = {'client', 'account'}
DELIVERY = {'destination', 'format'}
REPORT = {'dates', 'layout', 'zeroes', 'subtotals'}
FIELDS = CLIENT | DELIVERY | REPORT | {'delivery_date'}
# A conservative veto for explicit contradictions, never affirmative evidence.
DENIAL = re.compile(r"\b(?:no (?:[\w-]+ ){0,5}(?:check|test|readback|verification)|"
                    r"(?:not|never) (?:actually |directly )?(?:tested|checked|verified|inspected)|"
                    r"did (?:not|n't) (?:check|test|verify)|\d*[1-9]\d* missing)\b", re.I)


def label(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 1000


def validate_facts(facts, expected=False):
    if not isinstance(facts, dict) or not facts.keys() <= FIELDS:
        raise v.Conflict('Use supported readback facts')
    if expected:
        if not facts:
            raise v.Conflict('Provide the requested facts')
        for group in (CLIENT, DELIVERY, REPORT):
            if facts.keys() & group and not group <= facts.keys():
                raise v.Conflict('Incomplete requirements: ' + ', '.join(sorted(group - facts.keys())))
        if 'delivery_date' in facts and not DELIVERY <= facts.keys():
            raise v.Conflict('A delivery date needs a destination and format')
    for name, value in facts.items():
        if name in ('zeroes', 'subtotals'):
            if type(value) is not int or value < 0:
                raise v.Conflict('Use actual counts for ' + name)
        elif name in ('dates', 'layout'):
            if (not isinstance(value, list) or (expected and not value) or len(value) > 4096
                    or not all(label(item) for item in value)):
                raise v.Conflict('Use a bounded list for ' + name)
            if name == 'dates':
                if len(set(value)) != len(value):
                    raise v.Conflict('Duplicate date')
                for day in value:
                    iso_date(day)
        elif name == 'delivery_date':
            iso_date(value)
        elif not label(value):
            raise v.Conflict('Missing readback value for ' + name)
    return facts


def iso_date(day):
    if not label(day) or date.fromisoformat(day).isoformat() != day:
        raise v.Conflict('Use a local calendar date in YYYY-MM-DD form')


def gaps(task, check):
    """Never infer a successful check from the request label or a worker verdict."""
    expected = task.get('requirements', {})
    actual = check.get('readback') or {}
    if not isinstance(actual, dict) or not label(actual.get('source')) or not label(actual.get('surface')):
        return ['direct readback']
    facts = validate_facts(actual.get('facts', {}))
    missing = []
    target = task.get('outcome_surface', task['objective'])
    if actual['surface'] != target or check.get('surface') != target or check.get('basis') != 'direct':
        missing.append('surface')
    if (task.get('acceptance') or {}).get('mode') == 'scheduled' and 'delivery_date' not in expected:
        missing.append('scheduled destination and local date')
    for field, value in expected.items():
        if value != facts.get(field):
            missing.append(field)
    if check.get('verdict') == 'yes':
        if check.get('coverage') != 'full':
            missing.append('coverage')
        if DENIAL.search(check.get('observed', '')):
            missing.append('contradictory observation')
    return missing


def compare(task, check, row):
    if 'readback' in check:
        actual = check['readback']
        if (not isinstance(actual, dict) or set(actual) - {'surface','source','facts'}
                or not label(actual.get('surface')) or not label(actual.get('source'))):
            raise v.Conflict('Identify the actual readback surface and source')
        validate_facts(actual.get('facts', {}))
        row['readback'] = actual
    if row['verdict'] in ('yes', 'no'):
        if 'readback' not in row:
            raise v.Conflict('Record an independent Main readback before a conclusive verdict')
        missing = gaps(task, row)
        if missing:
            row.update(verdict='partial', coverage='partial', gaps=missing)
    return row

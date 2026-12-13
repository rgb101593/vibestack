"""Score one original assignment once, including failed attempts and review costs."""
import argparse
from collections import defaultdict
from decimal import InvalidOperation
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys

import cost
import vibestack as v

COUNTERS = ('rework', 'corrections', 'interventions', 'main_input', 'peak_context')
ROUTES = ('main', 'subagent', 'executor', 'mixed', 'specialist', 'unknown')


def setting(value):
    if value is None:
        return 'unknown'
    v.validate_executor(value)
    return value['model'] + '/' + value['thinking']


def score(record):
    """Validate measured inputs independently of the original owner's route decision."""
    data = record['metrics']['outcome']
    models = record['models']
    if not isinstance(data, dict) or not isinstance(models, dict):
        raise ValueError('Expected structured outcome and model observations')
    if not all(isinstance(data.get(k), str) and 0 < len(data[k].strip()) <= 160
               for k in ('origin', 'workload')):
        raise ValueError('Use a stable originating assignment and workload class')
    route = data['route']
    if route not in ROUTES or record['result'] not in ('pass', 'fail', 'blocked', 'not_run'):
        raise ValueError('Unknown route or result')
    for field in ('verified', 'reviewed', 'first_pass', 'safe'):
        if data.get(field) is not None and type(data[field]) is not bool:
            raise ValueError('Expected a boolean or null for ' + field)
    for field in COUNTERS + ('elapsed_seconds',):
        value = data.get(field)
        if value is None:
            continue
        numeric = (int, float) if field == 'elapsed_seconds' else (int,)
        if type(value) not in numeric or value < 0 or not isfinite(value):
            raise ValueError('Invalid measurement for ' + field)
    main = setting(models.get('main'))
    worker = setting(models.get('worker'))
    requested = setting(models.get('requested_worker'))
    delegated = route in ('subagent', 'executor', 'mixed', 'specialist')
    if route == 'main' and worker != 'unknown':
        raise ValueError('Attribute the actual worker or mark the route mixed')
    accepted = (record['result'] == 'pass' and data.get('verified') is True
                and bool(record.get('evidence')) and data.get('safe') is True
                and (not delegated or data.get('reviewed') is True))
    if record['result'] == 'pass' and (not accepted or route == 'unknown'):
        raise ValueError('Pass requires an observed route, safe verified outcome and applicable review')
    if data.get('first_pass') and (not accepted or data.get('rework') or data.get('corrections')):
        raise ValueError('A failed or corrected outcome cannot be a first-pass success')
    priced = None
    receipts = []
    if data.get('cost') is not None:
        inputs = data['cost']
        if not isinstance(inputs, dict):
            raise ValueError('Expected cost inputs with receipt references')
        roles = ['main'] + (['executor'] if delegated else [])
        roles = sorted(set(roles) | set(inputs.get('expected_roles', [])))
        priced = cost.evaluate(dict(inputs, expected_roles=roles, quality_accepted=accepted))
        receipts = [c['id'] for c in priced['components']]
        if route == 'main' and any(c['role'] == 'executor' for c in priced['components']):
            raise ValueError('Executor costs belong to a delegated or mixed route')
        if route == 'unknown':
            priced = None
    return dict(origin=data['origin'], workload=data['workload'], route=route, main=main,
                worker=worker, requested=requested, lane=record.get('lane', 'default'),
                continuation=record.get('continuation', 'unknown'),
                release=record['candidate']['vibestack_digest'], result=record['result'],
                accepted=accepted, data=data, cost=priced, receipts=receipts)


def validate(record):
    try:
        return score(record)
    except (KeyError, TypeError, ValueError, OverflowError, InvalidOperation) as exc:
        raise v.Conflict('Invalid outcome measurement: ' + str(exc)) from exc


def summarize(rows):
    accepted = [r for r in rows if r['accepted']]
    times = [r['data']['elapsed_seconds'] for r in accepted if r['data'].get('elapsed_seconds') is not None]
    priced = [r['cost'] for r in rows if r['cost'] and r['cost']['coverage_complete']]
    currencies = {p['currency'] for p in priced}
    bases = {c['basis'] for p in priced for c in p['components']}
    complete = bool(rows) and len(priced) == len(rows) and len(currencies) == len(bases) == 1
    total = sum(p['total'] for p in priced) if complete else None
    result = dict(assignments=len(rows), accepted=len(accepted),
                  failed=sum(r['result'] == 'fail' for r in rows),
                  blocked=sum(r['result'] == 'blocked' for r in rows),
                  unrun=sum(r['result'] == 'not_run' for r in rows),
                  unsafe=sum(r['data'].get('safe') is False for r in rows),
                  safety_unknown=sum(r['data'].get('safe') is None for r in rows),
                  first_pass=sum(r['data'].get('first_pass') is True for r in rows),
                  first_pass_observed=sum(r['data'].get('first_pass') is not None for r in rows),
                  cost_covered=len(priced), cost_basis=next(iter(bases)) if complete else None,
                  currency=next(iter(currencies)) if complete else None, total_cost=total,
                  cost_per_accepted=total / len(accepted) if complete and accepted else None,
                  verified_seconds_median=median(times) if times else None, verified_times=len(times),
                  settings_mismatch=sum(r['requested'] != r['worker'] for r in rows
                                        if 'unknown' not in (r['requested'], r['worker'])),
                  unobserved_worker=sum(r['route'] != 'main' and r['worker'] == 'unknown' for r in rows))
    result['cost_by_role'] = {
        role: sum(c['amount'] for p in priced for c in p['components'] if c['role'] == role)
        for role in ('main', 'executor', 'other')
    } if complete else None
    for k in COUNTERS:
        values = [r['data'][k] for r in rows if r['data'].get(k) is not None]
        result[k] = {'observed': len(values), 'median': median(values) if values else None,
                     'total': sum(values) if values and k != 'peak_context' else None}
    return result


def report(records):
    groups = defaultdict(list)
    rows = []
    origins, receipts = set(), set()
    legacy = 0
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get('metrics'), dict):
            raise ValueError('Supply evaluation records')
        if 'outcome' not in record['metrics']:
            legacy += 1
            continue
        row = validate(record)
        if row['origin'] in origins or receipts.intersection(row['receipts']):
            raise ValueError('Duplicate origin or charge. Consolidate retries under one original assignment')
        origins.add(row['origin'])
        receipts.update(row['receipts'])
        rows.append(row)
        fields = ('lane', 'release', 'continuation', 'workload', 'route', 'main', 'worker')
        groups[tuple(row[k] for k in fields)].append(row)
    return {'summary': summarize(rows), 'legacy_skipped': legacy,
            'groups': [dict(**dict(zip(fields, key)), **summarize(group))
                       for key, group in sorted(groups.items())],
            'promotes_models': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', type=Path, help='One evaluation record or a JSON list per file')
    args = parser.parse_args()
    try:
        records = []
        for path in args.files:
            value = v.load_json(path)
            records.extend(value if isinstance(value, list) else [value])
        print(json.dumps(report(records), allow_nan=False))
    except (OSError, ValueError, TypeError, v.Conflict) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        sys.exit(1)

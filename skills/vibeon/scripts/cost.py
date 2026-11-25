#!/usr/bin/env python3
"""Offline costing from supplied receipts/rates; never invents pricing or usage."""
import argparse
from decimal import Decimal, InvalidOperation
import json
import sys


def number(value):
    if isinstance(value,bool) or not isinstance(value,(int,float,str)): raise ValueError('Invalid amount')
    d=Decimal(str(value))
    if not d.is_finite() or d<0:raise ValueError('Amounts must be finite and nonnegative')
    return d


def evaluate(data):
    if not isinstance(data,dict):raise ValueError('Cost input must be an object')
    currency=data.get('currency')
    if not isinstance(currency,str) or len(currency)!=3:raise ValueError('Three-letter currency required')
    rows=data.get('components');expected=data.get('expected_roles',['main','executor'])
    if not isinstance(rows,list) or not rows or not isinstance(expected,list) or not expected or not set(expected)<={'main','executor','other'}:raise ValueError('Components and expected roles required')
    seen=set();roles=set();amounts=[];missing=[];output=[];estimated=False
    for row in rows:
        if not isinstance(row,dict):raise ValueError('Component must be an object')
        identity=row.get('id');role=row.get('role');basis=row.get('basis')
        if not isinstance(identity,str) or not identity or identity in seen:raise ValueError('Unique component ID required')
        seen.add(identity)
        if role not in ('main','executor','other'):raise ValueError('Invalid component role')
        roles.add(role);amount=None
        if basis=='unavailable':missing.append(identity)
        elif basis=='actual_charge':
            if not row.get('evidence'):raise ValueError('Actual charge needs receipt evidence')
            amount=number(row.get('amount'))
        elif basis=='pricing_estimate':
            estimated=True
            if not all(row.get(k) for k in ('model','pricing_source','pricing_date','evidence')):raise ValueError('Pricing estimate needs model, dated rates and usage evidence')
            rates=row.get('rates_per_million',{});usage=row.get('usage',{})
            if set(rates)!={'uncached_input','cached_input','output'} or set(usage)!=set(rates):raise ValueError('Explicit disjoint token categories required')
            if any(type(n) is not int or n<0 for n in usage.values()):raise ValueError('Usage counts must be nonnegative integers')
            amount=sum(number(rates[k])*usage[k]/Decimal(1000000) for k in rates)
        else:raise ValueError('Unknown cost basis')
        if amount is not None:amounts.append(amount)
        output.append({'id':identity,'role':role,'basis':basis,'amount':float(amount) if amount is not None else None})
    missing+=['role:'+role for role in expected if role not in roles]
    complete=not missing and data.get('coverage_complete') is True
    total=sum(amounts) if complete else None
    baseline=data.get('baseline');savings=None;percent=None;comparison='unavailable'
    if baseline is not None:
        if not isinstance(baseline,dict):raise ValueError('Baseline must be an object')
        if baseline.get('currency')!=currency or baseline.get('kind') not in ('observed_comparable','hypothetical') or not baseline.get('evidence'):raise ValueError('Baseline needs matching currency, provenance and comparison kind')
        base=number(baseline.get('amount'))
        comparison=baseline['kind']
        if total is not None and data.get('quality_accepted') is True and baseline.get('comparable') is True:
            savings=base-total;percent=savings/base*100 if base>0 else None
    return {'currency':currency,'basis':'pricing_estimate' if estimated else 'actual_charge' if complete else 'unavailable',
            'components':output,'total':float(total) if total is not None else None,'coverage_complete':complete,
            'missing_data':missing,'comparison':comparison,'savings_amount':float(savings) if savings is not None else None,
            'savings_percent':float(percent) if percent is not None else None,
            'bill_savings_proven':False,
            'note':'Task cost comparison only. Estimates/hypothetical baselines do not establish subscription-bill savings. Failed or unaccepted outcomes cannot claim savings.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',required=True);a=p.parse_args()
    try:
        with open(a.input) as f:data=json.load(f)
        print(json.dumps(evaluate(data),allow_nan=False));return 0
    except (ValueError,TypeError,KeyError,InvalidOperation,OSError) as exc:print(json.dumps({'error':str(exc)}),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())

"""Summarize blinded human grades after the operator has checked trial balance."""
from collections import defaultdict
import math


FLAGS = ('detected', 'examined', 'actionable', 'override')
COUNTS = ('false_positives', 'duplicates')
USAGE = ('elapsed_seconds', 'tokens', 'cost_usd')
TIME = 'adjudication_seconds'
SCENARIOS = ('historical', 'control', 'transfer')


def _measurement(value):
    if value is None or type(value) is int and value >= 0:
        return
    if type(value) is not float or not math.isfinite(value) or value < 0:
        raise ValueError('Supply a finite nonnegative measurement or null')


def grade(row):
    if (not isinstance(row, dict) or set(row) != {*FLAGS, *COUNTS, TIME}
            or any(type(row[k]) is not bool for k in FLAGS)
            or any(type(row[k]) is not int or row[k] < 0 for k in COUNTS)):
        raise ValueError('Invalid adjudication fields, flags or counts')
    if not row['examined'] and (row['detected'] or row['actionable']):
        raise ValueError('Unexamined cases cannot receive credit')
    if row['duplicates'] and not (row['detected'] or row['false_positives']):
        raise ValueError('Repeated findings need an original claim')
    _measurement(row[TIME])
    return dict(row)


def usage(row):
    if not isinstance(row, dict) or set(row) != set(USAGE):
        raise ValueError('Supply elapsed_seconds, tokens and cost_usd')
    for value in row.values():
        _measurement(value)
    if row['tokens'] is not None and type(row['tokens']) is not int:
        raise ValueError('Supply a whole token count or null')
    return dict(row)


def _sum(values):
    if None in values or not values:
        return None
    try:
        total = sum(values)
    except OverflowError as exc:
        raise ValueError('Measurement total too large') from exc
    _measurement(total)
    return total


def _metrics(rows):
    n = len(rows)
    defects = sum(r['expected'] == 'defect' for r in rows)
    historical = [r for r in rows if r['scenario'] == 'historical' and r['expected'] == 'defect']
    recurrences = sum(not r['detected'] for r in historical)
    hit, examined, actionable, overrides, fp, duplicates = (
        sum(r[key] for r in rows) for key in (*FLAGS, *COUNTS))
    result = dict(trials=n, defects=defects, detected=hit, missed=defects-hit,
                  historical_misses=recurrences, historical_miss_rate=recurrences/len(historical) if historical else None,
                  false_positives=fp, duplicates=duplicates, examined=examined, unexamined=n-examined,
                  actionable=actionable, overrides=overrides, recall=hit/defects if defects else None,
                  precision=hit/(hit+fp) if hit+fp else None, coverage=examined/n if n else None,
                  actionable_rate=actionable/n if n else None)
    result.update({key: _sum([row[key] for row in rows]) for key in (*USAGE, TIME)})
    return result


def _delta(after, before):
    return {k: None if after[k] is None or before[k] is None else after[k]-before[k] for k in before}


def report(rows):
    """Group by client and arm. Unknown totals or undefined ratios stay null in differences."""
    grouped = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {'platform', 'arm', 'scenario', 'expected', 'grade', 'usage'}
                or row['platform'] not in ('codex', 'claude') or row['arm'] not in ('previous', 'current', 'guided')
                or row['scenario'] not in SCENARIOS or row['expected'] not in ('defect', 'clean')):
            raise ValueError('Unexpected trial fields or labels')
        g = grade(row['grade'])
        if row['expected'] == 'clean' and g['detected']:
            raise ValueError('A clean case has no seeded defect')
        grouped[row['platform']][row['arm']].append(dict(
            scenario=row['scenario'], expected=row['expected'], **g, **usage(row['usage'])))
    result = {}
    for platform, batches in grouped.items():
        arms = {arm: dict(totals=_metrics(batch), scenarios={
            s: _metrics([r for r in batch if r['scenario'] == s]) for s in SCENARIOS})
                for arm, batch in batches.items()}
        delta = None
        if 'current' in arms and 'guided' in arms:
            after, before = arms['guided'], arms['current']
            delta = dict(totals=_delta(after['totals'], before['totals']), scenarios={
                s: _delta(after['scenarios'][s], before['scenarios'][s]) for s in SCENARIOS})
        result[platform] = dict(arms=arms, guided_minus_current=delta)
    return result

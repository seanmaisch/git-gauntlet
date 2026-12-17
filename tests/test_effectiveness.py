"""Human scoring semantics using synthetic measurements only."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'shared/scripts'))
from effectiveness import grade, report, usage


def trial(arm='current', scenario='historical', expected='defect', platform='codex', **scores):
    g = dict(detected=False, examined=True, false_positives=0, duplicates=0,
             actionable=False, override=False, adjudication_seconds=3.5)
    g.update(scores)
    return dict(arm=arm, platform=platform, scenario=scenario, expected=expected, grade=g,
                usage=dict(elapsed_seconds=12, cost_usd=.25, tokens=100))


class Effectiveness(unittest.TestCase):
    def test_historical_misses_and_transfer_are_separate(self):
        rows = [trial('previous'), trial('current', override=True),
                trial('guided', detected=True, actionable=True)]
        for arm in ('previous', 'current', 'guided'):
            rows += [trial(arm, 'control', 'clean', actionable=True),
                     trial(arm, 'transfer', detected=True, false_positives=1, duplicates=2)]
        rows += [trial(platform='claude', examined=False)]
        output = report(rows)
        json.dumps(output, allow_nan=False)
        guided = output['codex']['arms']['guided']
        self.assertEqual(guided['totals']['precision'], 2/3)
        self.assertEqual(guided['totals']['recall'], 1)
        self.assertEqual(guided['totals']['duplicates'], 2)
        self.assertEqual(guided['totals']['actionable_rate'], 2/3)
        self.assertEqual(guided['totals']['adjudication_seconds'], 10.5)
        self.assertEqual(guided['totals']['tokens'], 300)
        self.assertIsNone(guided['scenarios']['control']['recall'])
        delta = output['codex']['guided_minus_current']
        self.assertEqual(delta['totals']['recall'], .5)
        self.assertEqual(delta['totals']['historical_misses'], -1)
        self.assertEqual(delta['totals']['overrides'], -1)
        self.assertEqual(delta['scenarios']['historical']['historical_miss_rate'], -1)
        self.assertEqual(delta['scenarios']['transfer']['detected'], 0)
        missing = output['claude']['arms']['current']['totals']
        self.assertEqual((missing['coverage'], missing['unexamined'], missing['missed']), (0, 1, 1))
        self.assertIsNone(output['claude']['guided_minus_current'])

    def test_incomplete_telemetry_never_defaults_to_zero(self):
        rows = [trial(a, s) for a in ('current', 'guided') for s in ('historical', 'transfer')]
        rows[0]['usage']['cost_usd'] = None
        rows[2]['grade']['adjudication_seconds'] = None
        result = report(rows)['codex']
        self.assertIsNone(result['arms']['current']['totals']['cost_usd'])
        delta = result['guided_minus_current']
        self.assertIsNone(delta['totals']['cost_usd'])
        self.assertIsNone(delta['totals']['adjudication_seconds'])
        self.assertEqual(delta['scenarios']['transfer']['cost_usd'], 0)
        self.assertEqual(delta['totals']['elapsed_seconds'], 0)

    def test_malformed_grades_and_impossible_credit(self):
        base = trial()['grade']
        for row in ({}, dict(base, notes='excluded'), dict(base, detected=1),
                    dict(base, false_positives=True), dict(base, duplicates=-1),
                    dict(base, duplicates=1), dict(base, examined=False, actionable=True),
                    dict(base, examined=False, detected=True), dict(base, adjudication_seconds=float('inf'))):
            with self.subTest(row=row), self.assertRaises(ValueError):
                grade(row)
        with self.assertRaises(ValueError):
            report([trial(expected='clean', detected=True)])

    def test_invalid_usage_and_overflow(self):
        base = trial()['usage']
        for value in ({}, dict(base, tokens=.5), dict(base, cost_usd=True),
                      dict(base, cost_usd=float('nan')), dict(base, elapsed_seconds=-1)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                usage(value)
        with self.assertRaises(ValueError):
            report([trial(adjudication_seconds=1e308)]*2)

    def test_unknown_labels_are_rejected(self):
        for values in (dict(platform='other'), dict(scenario='new'), dict(arm='other'),
                       dict(expected='unknown'), dict(private_id='excluded')):
            with self.subTest(values=values), self.assertRaises(ValueError):
                report([dict(trial(), **values)])

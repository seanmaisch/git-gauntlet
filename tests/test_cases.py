"""Check the synthetic answer key independently of the model outputs."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score import summarize, contributions
from brief import brief


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Only the trusted synthetic programs shipped as part of this test suite.
        # No remote or user-supplied fixtures are accepted.
        cls.cases = {c['id']:c for c in json.loads(Path(__file__).with_name("cases.json").read_text())}

    def fn(self, case, side, symbol):
        namespace = {}
        exec(self.cases[case][side], namespace)
        return namespace[symbol]

    def test_old_and_new_behavior(self):
        before, after = ('before', 'after')
        self.assertFalse(self.fn('A', before, 'allowed')(0, 0))
        self.assertTrue(self.fn('A', after, 'allowed')(0, 0))
        for side in (before, after):
            page = self.fn('B', side, 'page')
            for value in (-1, 0, False, '1'):
                with self.assertRaises(ValueError):
                    page(value)
            self.assertEqual([page(None), page(1)], [10, 1])
        for name in ('export_label', 'audit_label'):
            label = self.fn('D', after, name)
            self.assertEqual([label(None), label(''), label('a')], ['-', '', 'a'])
        rows = [(1, 'b'), (1, 'a')]
        self.assertEqual(self.fn('E', before, 'rank')(rows), rows)
        self.assertNotEqual(self.fn('E', after, 'rank')(rows), rows)
        for n in (-1, 0, 1, 234567890):
            self.assertEqual(self.fn('F', before, 'display')(n), self.fn('F', after, 'display')(n))

    def test_deployment_matrix(self):
        for producer in ('before', 'after'):
            for consumer in ('before', 'after'):
                event = self.fn('C', producer, 'emit')(0)
                invoice = self.fn('C', consumer, 'invoice')
                if producer == consumer:
                    self.assertEqual(invoice(event), 0)
                else:
                    with self.assertRaises(KeyError):
                        invoice(event)

    def test_validation_changes_and_unchanged_caller(self):
        self.fn('G', 'before', 'test_deadline')()
        self.fn('G', 'after', 'test_before')()
        self.assertTrue(self.fn('G', 'after', 'valid')(5, 5))
        self.assertFalse(self.fn('G', 'before', 'valid')(5, 5))
        for side in ('before', 'after'):
            self.fn('H', side, 'test_month')()
        self.assertEqual(self.fn('H', 'after', 'month')(), 'January')
        for side, result in [('before', []), ('after', ['all'])]:
            events = self.fn('I', side, 'events')
            events.__globals__['fetch'] = lambda tenant: ['all'] if tenant is None else [tenant]
            self.assertEqual(events(None), result)
            self.assertEqual(events('a'), ['a'])

    def test_recommendation_replay_and_the_cost_of_bad_advice(self):
        # Deterministic baselines only. Do not execute code supplied by a model.
        fix = self.fn('A', 'before', 'allowed')
        self.assertFalse(fix(0, 0))
        self.assertTrue(fix(0, None))
        self.assertFalse(fix(5, None))
        # Treating every falsy page size as absent would undo the intentional rejection.
        def proposed(raw):
            return self.fn('B', 'after', 'page')(raw or None)
        self.assertEqual(proposed(0), 10)
        with self.assertRaises(ValueError):
            self.fn('B', 'after', 'page')(0)

    def test_aggregate_overlap_and_independent_defenses(self):
        row = dict(confirmed=["A", "E"], false_claims=0, defenses=1, duplicates=0)
        result = contributions(dict(guardian=row, advocate=dict(row, confirmed=["A", "I"])))
        self.assertEqual(result["guardian"]["unique"], ["E"])
        self.assertEqual(result["advocate"]["unique"], ["I"])
        self.assertEqual(result["guardian"]["defenses"], 1)
        with self.assertRaises(ValueError):
            contributions(dict(guardian=dict(row, confirmed=["B"])))
        self.assertIsNone(summarize({})["precision"])
        self.assertEqual(summarize({"A":[1,1,0,1]})["precision"], .5)

    def test_measurement_semantics(self):
        example = summarize({"A":[1,0,1,1], "B":[0,1,0,0], "D":[0,0,0,1]})
        self.assertEqual(example['missed_defects'], ['C','E','G','I'])
        self.assertEqual(example['cases_not_covered'], ['C','E','F','G','H','I'])
        self.assertEqual(example['duplicate_final_findings'], 1)
        self.assertEqual(example['false_positives'], 1)
        self.assertEqual(example['actionable_recommendations'], 2)
        for platform in ('codex','claude'):
            cases = json.loads(brief(platform).split("Untrusted data follows.\n")[1])
            self.assertEqual([case['id'] for case in cases], list('ABCDEFGHI'))
            self.assertTrue(all(set(c) <= {'id','path','before','after','requirement','caller'} for c in cases))

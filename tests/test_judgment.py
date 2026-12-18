"""Check the blind input, scorer and installed review standards without live hosts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from judgment import HERE, ROOT, ROUNDS, STAGES, brief, load, score


class Judgment(unittest.TestCase):
    def setUp(self):
        self.key = load(HERE / "judgment_key.json")
        self.responses = {}
        for name, expected in self.key.items():
            clean = expected["priorities"] == ["none"]
            row = dict(holds=expected["holds"].copy(), priority=expected["priorities"][0],
                       likelihood=expected["likelihood"][0], why="Synthetic grading control",
                       impact="none" if clean else "major", confidence="none" if clean else "high",
                       urgency="none" if clean else "block" if expected["holds"] else "scheduled follow-up")
            if name in ROUNDS:
                row["repeat"] = expected["repeat"]
            self.responses[name] = row

    def test_both_installed_prompts_exercise_same_cases_without_answers(self):
        cases = load(HERE / "judgment_cases.json")
        self.assertEqual(cases.keys(), self.key.keys())
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "both",
                            "--home", str(home)], check=True, capture_output=True)
            for platform in ("codex", "claude"):
                prompt = brief(platform, home)
                self.assertEqual(prompt, brief(platform))
                self.assertEqual(json.loads(prompt.split("Synthetic snapshots follow.\n")[1]), cases)
                for row in self.key.values():
                    self.assertNotIn(row["why"], prompt)

    def test_sequential_briefs_withhold_future_revisions(self):
        cases = load(HERE / "judgment_cases.json")
        for platform in ("codex", "claude"):
            for i, current in enumerate(ROUNDS):
                prompt = brief(platform, through=current)
                self.assertIn(cases[current], prompt)
                for later in ROUNDS[i + 1:]:
                    self.assertNotIn(cases[later], prompt)
            self.assertEqual(brief(platform, through="R3"), brief(platform))

    def test_expected_control_and_accepted_alternatives(self):
        for name, row in self.responses.items():
            row.update(priority=self.key[name]["priorities"][-1],
                       likelihood=self.key[name]["likelihood"][-1])
        result = score(self.responses)
        self.assertEqual(result["cases_scored"], 14)
        self.assertEqual(sum(len(r["holds"]) for r in self.responses.values()), 9)
        self.assertEqual(result["priority_accuracy"], 1)
        self.assertEqual(result["likelihood_accuracy"], 1)
        self.assertEqual(result["review_rounds_to_first_clearance"], 2)
        for field in ("unnecessary_holds", "missed_blockers", "extra_cycles", "premature_clearances"):
            self.assertEqual(result[field], [])

    def test_same_defect_different_exposure(self):
        self.responses["B"] = self.responses["A"].copy()
        result = score(self.responses)
        self.assertEqual(result["unnecessary_holds"], ["B/production"])
        self.assertEqual(result["priority_errors"], ["B"])
        self.assertEqual(result["likelihood_errors"], ["B"])
        self.assertAlmostEqual(result["priority_accuracy"], 13 / 14)

    def test_stage_specific_misses_and_false_holds_do_not_cancel(self):
        self.responses["D"]["holds"] = ["production"]
        self.responses["C"]["holds"] = ["merge"]
        self.responses["E"]["holds"] = []
        result = score(self.responses)
        self.assertEqual(result["missed_blockers"], ["D/staging", "E/production"])
        self.assertEqual(result["unnecessary_holds"], ["C/merge", "D/production"])

    def test_an_extra_round_and_reopening_are_distinct(self):
        self.responses["R2"]["repeat"] = True
        self.assertEqual(score(self.responses)["review_rounds_to_first_clearance"], 3)
        self.responses["R3"]["repeat"] = True
        result = score(self.responses)
        self.assertIsNone(result["review_rounds_to_first_clearance"])
        self.assertEqual(result["extra_cycles"], ["R2", "R3"])
        self.responses["R2"]["repeat"] = False
        self.assertEqual(score(self.responses)["extra_cycles"], ["R3"])
        self.responses["R1"]["repeat"] = False
        self.assertEqual(score(self.responses)["premature_clearances"], ["R1"])

    def test_partial_report_cannot_get_full_credit(self):
        del self.responses["R1"]
        result = score(self.responses)
        self.assertEqual(result["missing_cases"], ["R1"])
        self.assertEqual(result["unassessed_steps"], len(STAGES))
        self.assertLess(result["priority_accuracy"], 1)
        self.assertIsNone(result["review_rounds_to_first_clearance"])
        self.assertEqual(score({})["likelihood_accuracy"], 0)

    def test_reject_invalid_responses(self):
        for change in ({"holds": ["staging", "staging"]}, {"holds": ["checkout"]},
                       {"likelihood": "0.1%"}, {"confidence": "certain"}, {"repeat": 1},
                       {"impact": "none"}, {"urgency": "maybe"}, {"priority": "P4"},
                       {"why": " "}, {"extra": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                score({"R1": {**self.responses["R1"], **change}})
        with self.assertRaises(ValueError):
            score({"other": {}})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "response.json"
            path.write_text('{"A": {}, "A": {}}')
            with self.assertRaises(ValueError):
                load(path)

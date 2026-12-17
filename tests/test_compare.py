"""Synthetic measurements only. No clients, live services or profile access."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import TASK, KEY, blind, prepare, read, reveal, write


class BlindComparison(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "trial"
        self.arms = ["codex:one", "codex:two", "claude:one", "claude:two"]
        prepare(self.root, self.arms, 2)
        private = read(self.root / "plan.json")
        self.plan = private["trials"]
        self.ids = {k: v for v, k in private["cases"].items()}

    def freeze(self):
        first = set()
        for trial, arm in self.plan.items():
            answers = {self.ids["A"]: "Zero falls back to five.", self.ids["B"]: "Validated by caller."}
            write(self.root / "responses" / (trial + ".json"),
                  dict(answers=answers, elapsed_seconds=10, tokens=1000,
                       cost_usd=None if arm in first else 0))
            first.add(arm)
        blind(self.root)

    def grade(self):
        for packet in (self.root / "blind").glob("*.json"):
            result = subprocess.run([sys.executable, "-B", "score.py", packet.name],
                                    cwd=packet.parent, text=True, capture_output=True,
                                    input="\n1 0 1 1\n0 0 0 1\n", check=True)
            write(packet.with_suffix(".grade.json"), json.loads(result.stdout))

    def test_common_input_separate_key_and_timed_grading(self):
        self.freeze()
        packets = self.root / "blind"
        task = (self.root / "task.txt").read_text()
        self.assertTrue((packets / "task.txt").read_text().startswith(task))
        ids = {x["id"] for x in json.loads(task.removeprefix(TASK))}
        self.assertEqual(ids, set(self.ids.values()))
        self.assertTrue(ids.isdisjoint(KEY))
        for name in ids:
            self.assertRegex(name, r"^[a-f0-9]{12}$")
        self.assertNotIn(KEY["A"][1], task)
        self.assertEqual(len(self.plan), 8)
        self.assertEqual(len(list(packets.glob("*.json"))), 8)
        for packet in packets.glob("*.json"):
            self.assertEqual(set(read(packet)), {"A", "B"})
            self.assertNotIn(packet.stem, self.plan)
        self.assertFalse((packets / "key.json").exists())
        self.grade()
        result = reveal(self.root)
        self.assertEqual(set(result), set(self.arms))
        for arm in result.values():
            scores = arm["mean_per_trial"]
            self.assertEqual(len(arm["trials"]), 2)
            self.assertEqual(scores["detected"], 1)
            self.assertEqual(scores["recall"], .2)
            self.assertEqual(scores["cases_not_covered"], 7)
            self.assertEqual(scores["duplicate_final_findings"], 1)
            self.assertEqual(scores["actionable_recommendations"], 2)
            self.assertEqual(scores["tokens"], 1000)
            self.assertEqual(scores["elapsed_seconds"], 10)
            self.assertGreaterEqual(scores["adjudication_seconds"], 0)
            self.assertIsNone(scores["cost_usd"])

    def test_no_dropping_trials_or_unblinding_answers(self):
        with self.assertRaises(FileNotFoundError):
            blind(self.root)
        for trial in self.plan:
            write(self.root / "responses" / (trial + ".json"), dict(answers={}))
        path = self.root / "responses" / (next(iter(self.plan)) + ".json")
        case = self.ids["A"]
        for row in (dict(answers={case: "Using Claude Code"}), dict(answers={case: "Git Gauntlet"}),
                    dict(answers={case: "From arm two"}), dict(answers={"A": "old ID"}),
                    dict(answers={}, tokens=0.5), dict(answers={}, elapsed_seconds=False),
                    dict(answers={}, cost_usd=float("nan")), dict(answers={}, author="hidden")):
            path.write_text(json.dumps(row))
            with self.subTest(row=row), self.assertRaises(ValueError):
                blind(self.root)
        path.write_text('{"answers":{"%s":"a","%s":"b"}}' % (case, case))
        with self.assertRaises(ValueError):
            blind(self.root)
        self.assertFalse((self.root / "blind").exists())

    def test_reject_drift_and_preserve_aborted_runs(self):
        for trial in self.plan:
            write(self.root / "responses" / (trial + ".json"), dict(answers={}))
        path = self.root / "task.txt"
        original = path.read_bytes()
        path.write_text("only easy cases")
        with self.assertRaises(ValueError):
            blind(self.root)
        path.write_bytes(original)
        blind(self.root)
        self.grade()
        for arm in reveal(self.root).values():
            self.assertEqual(arm["mean_per_trial"]["cases_not_covered"], 9)
            self.assertEqual(arm["mean_per_trial"]["recall"], 0)
            self.assertIsNone(arm["mean_per_trial"]["precision"])

    def test_reject_plan_edits_unbalanced_or_extra_attempts(self):
        for trial in self.plan:
            write(self.root / "responses" / (trial + ".json"), dict(answers={}))
        extra = self.root / "responses" / "retry.json"
        write(extra, dict(answers={}))
        with self.assertRaisesRegex(ValueError, "Unexpected files"):
            blind(self.root)
        extra.unlink()
        path = self.root / "plan.json"
        plan = read(path)
        trial = next(iter(self.plan))
        plan["trials"][trial] = "claude:unknown"
        path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "after freeze"):
            blind(self.root)
        del plan["trials"][trial]
        path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "after freeze"):
            blind(self.root)
        # A stale schedule is still unbalanced even if its checksum was recomputed.
        self.rehash(path)
        with self.assertRaisesRegex(ValueError, "Invalid trial plan"):
            blind(self.root)

    @staticmethod
    def rehash(path):
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        path.with_suffix(".sha256").write_text(json.dumps(checksum))

    def test_reject_replayed_grade_and_changed_usage(self):
        self.freeze()
        self.grade()
        first, second, *_ = (self.root / "blind").glob("*.grade.json")
        saved = first.read_bytes()
        first.write_bytes(second.read_bytes())
        with self.assertRaisesRegex(ValueError, "Mismatched response"):
            reveal(self.root)
        first.write_bytes(saved)
        path = self.root / "key.json"
        key = read(path)
        next(iter(key.values()))["tokens"] = -200
        path.write_text(json.dumps(key))
        with self.assertRaisesRegex(ValueError, "after freeze"):
            reveal(self.root)
        self.rehash(path)
        with self.assertRaisesRegex(ValueError, "Invalid tokens"):
            reveal(self.root)

    def test_answer_and_grade_integrity(self):
        self.freeze()
        with self.assertRaises(FileNotFoundError):
            reveal(self.root)
        self.grade()
        packet = next((self.root / "blind").glob("*.grade.json"))
        original = read(packet)
        for change in (dict(sha256="wrong"), dict(rows={}),
                       dict(rows={"A": [1, 0, 0, 1], "B": [1, 0, 0, 1]})):
            packet.write_text(json.dumps(dict(original, **change)))
            with self.assertRaises(ValueError):
                reveal(self.root)

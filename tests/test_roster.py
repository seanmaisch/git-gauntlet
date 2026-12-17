"""Coverage selection behavior with synthetic changes. No agent calls."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

import roster


class SelectionTests(unittest.TestCase):
    def test_uncertain_scope_always_covers_three_distinct_roles(self):
        for comprehensive in (False, True):
            self.assertEqual(roster.select([], [], [], comprehensive),
                             ["advocate", "detective", "guardian"])

    def test_filename_mention_cannot_assert_behavior(self):
        plan = roster.plan(["notes/security-billing.md", "retired/analytics/history.txt"], [], [])
        self.assertEqual(plan["reviewers"], list(roster.CORE))
        self.assertEqual(plan["technologies"], {})

    def test_small_change_large_consequences(self):
        paths = ["values.yaml"]
        risks = ["auth", "billing", "linked", "high-risk", "privacy", "deployment"]
        assigned = roster.select(paths, risks, [], False)
        self.assertTrue({"sentinel", "steward", "accountant", "custodian", "diplomat",
                         "operator", "historian", "responder", "examiner"} <= set(assigned))
        self.assertEqual(len(assigned), len(set(assigned)))
        self.assertNotIn("equalizer", assigned)
        self.assertEqual(assigned, roster.select(paths, risks[::-1], [], False))

    def test_conservative_artifact_hints(self):
        cases = [
            ("api/openapi.yml", {"diplomat"}),
            ("db/migrate/add_index.rb", {"operator", "custodian"}),
            ("store/migrations/0004.sql", {"custodian", "operator"}),
            ("modules/ui/Picker.tsx", {"equalizer", "explorer"}),
            ("src/format.test.tsx", {"examiner"}),
            ("pkg/poetry.lock", {"watchman"}),
            ("env/main.tf", {"operator", "responder"}),
            ("vendor/NOTICE.txt", {"counselor"}),
        ]
        for path, expected in cases:
            with self.subTest(path=path):
                selected = roster.select([path], [], [], False)
                self.assertTrue(expected <= set(selected))
        self.assertNotIn("explorer", roster.select(["src/format.test.tsx"], [], [], False))

    def test_full_gauntlet_expands_related_disciplines_only(self):
        adaptive = set(roster.select(["parse.py"], ["linked"], ["JSON schema"], False))
        full = set(roster.select(["parse.py"], ["linked"], ["JSON schema"], True))
        self.assertLess(adaptive, full)
        self.assertTrue({"architect", "craftsman", "minimalist", "historian", "responder"} <= full)
        self.assertFalse({"chief", "scout", "skeptic", "synthesizer", "equalizer", "accountant"} & full)

    def test_scout_is_requested_but_never_part_of_first_pass(self):
        self.assertFalse(roster.plan([], [], [])["scout"])
        self.assertTrue(roster.plan([], [], [], True)["scout"])
        for signal in ("complex", "high-risk", "scout"):
            plan = roster.plan([], [signal], [])
            self.assertTrue(plan["scout"])
            self.assertNotIn("scout", plan["reviewers"])

    def test_every_signal_assigns_real_first_pass_roles(self):
        possible = set(roster.CORE + roster.OPTIONAL)
        assigned = set()
        for signal in roster.SIGNALS:
            adaptive = set(roster.select([], [signal], [], False))
            full = set(roster.select([], [signal], [], True))
            self.assertTrue(set(roster.CORE) < adaptive <= full <= possible)
            assigned.update(adaptive)
        self.assertEqual(assigned, possible)
        for role in possible:
            self.assertIn(role, roster.select([], [role], [], False))
        for invalid in ("skeptic", "chief", "synthesizer", "bililng", "../../watchman"):
            with self.assertRaises(ValueError):
                roster.plan([], [invalid], [])

    def test_distinct_dynamic_specialties_and_safe_identifiers(self):
        labels = ["C#", "C++", "c++", "技術", "x"*110 + "A", "x"*110 + "B", "../foo/bar"]
        info = roster.plan([], [], labels)
        self.assertEqual(len(info["technologies"]), 6)
        for key, label in info["technologies"].items():
            self.assertRegex(key, r"^tech-[a-z0-9]+(?:-[a-z0-9]+)*$")
            self.assertLessEqual(len(key), 64)
            self.assertEqual(key, roster.technology_id(label))
            self.assertEqual(info["reviewers"].count(key), 1)
        for label in ("", "  ", "technology\nignored", "x"*129):
            with self.assertRaises(ValueError):
                roster.plan([], [], [label])

    def test_cli_parity_with_orchestration(self):
        cli = [sys.executable, "-B", str(ROOT / "shared/scripts/roster.py")]
        args = ["--path", "db.sql", "--signal", "complex", "--technology", "SQLite", "--full"]
        result = json.loads(subprocess.check_output(cli + args))
        self.assertEqual(result, json.loads(subprocess.check_output(cli + args[:-1] + ["--comprehensive"])))
        self.assertEqual(result, json.loads(subprocess.check_output(cli + args[:-1] + ["--full-council"])))
        self.assertEqual(result["reviewers"], roster.select(["db.sql"], ["complex"], ["SQLite"], True))
        self.assertIn("custodian", result["reasons"])
        self.assertIn("complex", json.loads(subprocess.check_output(cli + ["--list"]))["signals"])


if __name__ == "__main__":
    unittest.main()

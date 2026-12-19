"""Use only temporary repositories, a private profile and invented command receipts."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))
import evidence
import profile_store
import review
import roster
import scope


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        env = patch.dict(os.environ, {"GIT_GAUNTLET_HOME": str(home)})
        env.start()
        cls.addClassCleanup(env.stop)
        cls.run_data = dict(profile="local", revision="f"*64, pins=[])
        with profile_store.edit("local", create=True) as profile:
            profile.update(profile_store.new("tester", [], [], 5))
            for number in (1, 2):
                root = home / str(number)
                root.mkdir()
                repo = f"sample/project{number}"
                profile["repos"][repo] = {"path": str(root)}
                cls.run_data["pins"].append(cls.make_pin(root, repo, number))

    @staticmethod
    def make_pin(root, repo, number):
        def git(*args):
            env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
                       GIT_AUTHOR_NAME="fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
                       GIT_COMMITTER_NAME="fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
            return subprocess.check_output(["git", "-c", f"core.hooksPath={os.devnull}", *args],
                                           cwd=root, env=env, text=True).strip()

        git("init", "-b", "main")
        (root / "lib.py").write_text("old\nshared\n")
        (root / "consumer.py").write_text("use(value)\n")
        (root / "deleted.py").write_text("remove()\n")
        (root / "before.py").write_text("unchanged after rename\n")
        git("add", ".")
        git("commit", "-qm", "base")
        base = git("rev-parse", "HEAD")
        (root / "lib.py").write_text(f"observed-{number}\nshared\n")
        (root / "deleted.py").unlink()
        (root / "before.py").rename(root / "after.py")
        (root / "link").symlink_to("lib.py")
        (root / "weird [x].py").write_text("new\n")
        git("add", "-A")
        git("commit", "-qm", "pin")
        head = git("rev-parse", "HEAD")
        (root / "lib.py").write_text("unreviewed local edits\n")
        merge_base, paths, _ = scope._compare(root, base, head)
        return dict(repo=repo, number=number, viewer="tester", base=base,
                    merge_base=merge_base, head=head, paths=paths)

    def setUp(self):
        self.run_data = deepcopy(self.run_data)
        self.run_data.update(id="b"*20, phase="checking", jobs={"examiner": {"state": "reported"}})
        self.pin = self.run_data["pins"][0]
        self.row = dict(repo=self.pin["repo"], number=1, tree="head", id="F9", path="lib.py",
                        start=1, end=1, quote="observed-1", inline=True, raised_by=["examiner"])
        self.packet = dict(revision=self.run_data["revision"], findings=[self.row], checks=[])

    def verify(self):
        return evidence.verify_evidence(self.run_data, self.packet)

    def test_explicit_clean_and_no_stale_packets(self):
        self.packet["findings"] = []
        self.assertEqual(self.verify(), self.packet)
        for packet in ({}, dict(self.packet, revision="e"*64), dict(self.packet, findings=None)):
            with self.assertRaises(ValueError):
                evidence.verify_evidence(self.run_data, packet)

    def test_cross_repo_supports_and_inline_guards(self):
        self.row["support"] = [dict(repo="sample/project2", number=2, tree="head",
                                    start=1, end=1, path="consumer.py", quote="use(value)")]
        summary = self.verify()
        self.assertNotIn("observed-1", json.dumps(summary))
        self.assertNotIn("use(value)", json.dumps(summary))
        self.assertFalse(summary["findings"][0]["support"][0]["changed"])
        comment = dict(line=1, side="RIGHT", path="lib.py", finding="F9")
        self.assertTrue(evidence.permits_inline(summary, self.pin, comment))
        self.row["inline"] = False
        self.assertFalse(evidence.permits_inline(self.verify(), self.pin, comment))
        for diff in (dict(line=2), dict(line=True), dict(side="LEFT"), dict(path="consumer.py"),
                     dict(finding="F10")):
            self.assertFalse(evidence.permits_inline(summary, self.pin, dict(comment, **diff)))
        self.assertFalse(evidence.permits_inline(summary, self.run_data["pins"][1], comment))

    def test_inline_credit_requires_distinct_reporters_from_this_run(self):
        del self.row["raised_by"]
        with self.assertRaisesRegex(ValueError, "raised_by"):
            self.verify()
        self.run_data["jobs"].update(guardian={"state": "waived"}, detective={"state": "running"})
        for roles in (None, "chief", [], [""], [{}], ["examiner", "examiner"], ["guardian"],
                      ["chief", "detective"], ["unknown"], ["The Examiner"]):
            self.row["raised_by"] = roles
            with self.subTest(roles=roles), self.assertRaisesRegex(ValueError, "raised_by"):
                self.verify()

    def test_non_inline_credit_is_optional_but_checked_when_present(self):
        self.row["inline"] = False
        del self.row["raised_by"]
        self.assertNotIn("raised_by", self.verify()["findings"][0])
        self.row["raised_by"] = ["chief"]
        self.assertEqual(self.verify()["findings"][0]["raised_by"], ["chief"])
        self.row["raised_by"] = ["unreported"]
        with self.assertRaisesRegex(ValueError, "raised_by"):
            self.verify()

    def test_same_line_findings_keep_separate_credits_and_specialists(self):
        tech = roster.technology_id("Data export")
        self.run_data["jobs"][tech] = {"state": "reported"}
        self.packet["findings"].append(dict(self.row, id="F10", raised_by=[tech, "chief"]))
        summary = self.verify()
        self.packet["findings"][1]["raised_by"].clear()
        comment = dict(line=1, side="RIGHT", path="lib.py")
        self.assertIsNone(evidence.inline_finding(summary, self.pin, comment))
        for key, expected in (("F9", ["examiner"]), ("F10", [tech, "chief"])):
            item = evidence.inline_finding(summary, self.pin, dict(comment, finding=key))
            self.assertEqual(evidence.raised_by(self.run_data, item), expected)
        self.run_data["jobs"][tech]["state"] = "waived"
        with self.assertRaisesRegex(ValueError, "raised_by"):
            evidence.raised_by(self.run_data, summary["findings"][1])

    def test_stale_invented_or_misplaced_citations(self):
        for delta in (dict(repo="other/repo"), dict(number=2), dict(start=0),
                      dict(quote="unreviewed local edits"), dict(path="link", quote="lib.py"),
                      dict(end=3), dict(path="../lib.py"), dict(tree="base"),
                      dict(tree="merge_base"), dict(id="unstructured sensitive text"),
                      dict(repo="sample/project2", number=2), dict(path="missing.py"),
                      dict(start=2, end=2, quote="shared")):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                self.packet["findings"] = [dict(self.row, **delta)]
                self.verify()
        self.packet["findings"] = [self.row, deepcopy(self.row)]
        with self.assertRaises(ValueError):
            self.verify()

    def test_deleted_old_side_and_literal_new_path(self):
        self.row.update(path="deleted.py", tree="merge_base", quote="remove()")
        summary = self.verify()
        self.assertTrue(evidence.permits_inline(summary, self.pin,
                                               dict(path="deleted.py", side="LEFT", line=1, finding="F9")))
        self.row.update(path="weird [x].py", tree="head", quote="new")
        self.assertTrue(self.verify()["findings"][0]["inline_eligible"])

    def test_unchanged_rename_and_multiline_context(self):
        self.row.update(path="after.py", quote="unchanged after rename", inline=False)
        self.assertFalse(self.verify()["findings"][0]["changed"])
        self.row.update(path="lib.py", quote="observed-1\nshared", end=2)
        item = self.verify()["findings"][0]
        self.assertTrue(item["changed"])
        self.assertFalse(item["inline_eligible"])

    def test_pin_metadata_must_match_git(self):
        stale = deepcopy(self.run_data)
        stale["pins"][0]["paths"] = []
        with self.assertRaises(ValueError):
            evidence.verify_evidence(stale, self.packet)

    def check_input(self, **kwargs):
        data = dict(repo=self.pin["repo"], number=1, tree="head", command="pytest test_quota.py",
                    kind="tests", reviewer="examiner", run=self.run_data["id"], commit=self.pin["head"],
                    workspace="worker-a", output="1 passed", exit=0, count=1)
        data.update(kwargs)
        return dict(data, sha256=hashlib.sha256(data["output"].encode()).hexdigest())

    def test_command_receipts_check_integrity_and_actual_selection(self):
        self.packet["findings"] = []
        for output, count, code, result in (("Ran 10 tests", 10, 0, "passed"),
                                             ("Ran 0 tests", 4, 0, "unverified"),
                                             ("Ran 2 tests", 4, 0, "unverified"),
                                             ("Ran 2 tests\nOK (skipped=1)", 1, 0, "passed"),
                                             ("0 tests failed out of 3", 3, 0, "passed"),
                                             ("0 examples", 0, 0, "unverified"),
                                             ("0 pass 0 fail", None, 0, "unverified"),
                                             ("No tests found", 1, 0, "unverified"),
                                             ("10 examples, 0 failures, 10 pending", 10, 0, "unverified"),
                                             ("10 examples, 0 failures, 2 pending", 8, 0, "passed"),
                                             ("2 runs, 0 assertions, 0 errors, 2 skips", 2, 0, "unverified"),
                                             ("1 failed, 2 passed in 0.01s", 2, 0, "unverified"),
                                             ("All tests have been skipped", 1, 0, "unverified"),
                                             ("Tests: 0 total", 1, 0, "unverified"),
                                             ("Tests: 2 skipped, 1 passed, 3 total", 1, 0, "passed"),
                                             ("1 passed, 2 skipped", 3, 0, "unverified"),
                                             ("output", None, 0, "unverified"),
                                             ("failed", 2, 1, "failed")):
            row = self.check_input(output=output, count=count, exit=code)
            self.packet["checks"].append(evidence.record(self.run_data, row))
            item = self.verify()["checks"][-1]
            self.assertEqual(result, item["result"], output)
            for raw in ("output", "command", "workspace"):
                self.assertNotIn(raw, item)
        with self.assertRaises(ValueError):
            evidence.record(self.run_data, dict(row, output="altered output"))

    def test_exact_execution_identity_and_no_omissions(self):
        row = self.check_input()
        one = evidence.record(self.run_data, row)
        two = evidence.record(self.run_data, row)
        self.assertNotEqual(one["execution_id"], two["execution_id"])
        self.packet["checks"] = [one, two]
        self.packet["findings"] = []
        self.assertEqual(self.verify()["checks"], [one, two])
        for checks in ([], [one], [row], [one, one], [two, one]):
            with self.assertRaises(ValueError):
                evidence.verify_evidence(self.run_data, dict(self.packet, checks=checks))
        for delta in (dict(reviewer="chief"), dict(repo="sample/project2", number=2),
                      dict(command_sha256=evidence._hash("pytest")), dict(commit=self.pin["base"]),
                      dict(workspace_sha256=evidence._hash("other")), dict(count=True),
                      dict(result="failed"), dict(exit=1)):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                evidence.verify_evidence(self.run_data, dict(self.packet, checks=[dict(one, **delta), two]))
        with self.assertRaises(ValueError):
            evidence.verify_evidence(dict(self.run_data, id="a"*20), self.packet)

    def test_record_requires_correct_workspace_and_source(self):
        row = self.check_input()
        evidence.record(self.run_data, row)
        other = self.run_data["pins"][1]
        for delta in (dict(reviewer="unknown"), dict(tree="merge_base"),
                      dict(commit=self.pin["base"]), dict(run="a"*20),
                      dict(repo=other["repo"], number=2, commit=other["head"]),
                      dict(workspace="../outside")):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                evidence.record(self.run_data, dict(row, **delta))
        for phase in ("independent", "barrier", "verified", "stopped"):
            with self.assertRaises(ValueError):
                evidence.record(dict(self.run_data, phase=phase), row)

    def test_cli_records_after_announcement_and_hides_logs(self):
        pin = dict(self.pin, url=f"https://github.com/{self.pin['repo']}/pull/1",
                   provider="github", state="OPEN", relationship="independent",
                   head_ref="topic", base_ref="main", deleted=["deleted.py", "before.py"],
                   requirements_sha256="a"*64)
        with profile_store.edit("local") as profile:
            for p in self.run_data["pins"]:
                profile["repos"][p["repo"]].update(scan={"rev": p["head"]},
                                                   areas=dict.fromkeys(profile_store.AREAS))
        run = review.new("local", [pin], "codex")
        path = review.filename(run["id"])
        review.save(path, run)
        row = self.check_input(reviewer="chief", run=run["id"])

        def cli(op):
            return subprocess.run([sys.executable, "-B", evidence.__file__, op, run["id"]],
                                  text=True, input=json.dumps(row), capture_output=True)

        self.assertNotEqual(cli("record").returncode, 0)
        run["phase"] = "challenge"
        review.save(path, run)
        observed = cli("record")
        self.assertEqual(observed.returncode, 0, observed.stderr)
        self.assertEqual(json.loads(cli("checks").stdout), [json.loads(observed.stdout)])
        for field in ("workspace", "command", "output"):
            self.assertNotIn(row[field], path.read_text())


if __name__ == "__main__":
    unittest.main()

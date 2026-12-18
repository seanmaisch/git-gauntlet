"""Check discovery against local Git refs, without a host or credentials."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))
import branch_context as branches


class LocalBranches(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.git("init", "-q", "-b", "local")
        self.tree = self.git("mktree")
        self.scanned = self.tip("refs/heads/local", 1)

    def git(self, *args, day=1):
        date = f"2025-01-{day:02}T12:00:00Z"
        env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_ALLOW_PROTOCOL="", GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date,
                   GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                   GIT_AUTHOR_EMAIL="fixture@example.invalid", GIT_COMMITTER_EMAIL="fixture@example.invalid")
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args],
                                       cwd=self.root, input="", env=env, text=True).strip()

    def tip(self, ref, day):
        rev = self.git("commit-tree", self.tree, "-m", ref, day=day)
        self.git("update-ref", ref, rev)
        return rev

    def test_detached_checkout_and_other_work_are_distinct_from_origin_default(self):
        default = self.tip("refs/remotes/origin/guide", 2)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/guide")
        feature = self.tip("refs/remotes/origin/preview/grid", 9)
        local = self.tip("refs/heads/other", 7)
        self.git("checkout", "-q", "--detach", self.scanned)
        self.git("update-ref", "refs/heads/old-default", default)
        self.git("update-ref", "refs/remotes/origin/other", local)
        self.git("update-ref", "refs/remotes/origin/pinned", self.scanned)
        self.tip("refs/remotes/unrelated/experiment", 11)
        self.tip("refs/tags/archive", 12)
        self.tip("refs/private/notes", 13)
        result = branches.discover(self.root, self.scanned)
        self.assertEqual(result, {
            "default": {"ref": "refs/remotes/origin/guide", "rev": default},
            "candidates": [{"ref": "refs/remotes/origin/preview/grid", "rev": feature},
                           {"ref": "refs/heads/other", "rev": local}],
            "issues": [], "omitted": 0})
        self.assertEqual(self.git("rev-parse", "HEAD"), self.scanned)
        self.assertEqual(self.git("branch", "--show-current"), "")

    def test_default_matches_scan_and_has_no_alternate(self):
        self.git("update-ref", "refs/remotes/origin/base", self.scanned)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/base")
        result = branches.discover(self.root, self.scanned)
        self.assertEqual(result["default"]["rev"], self.scanned)
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["issues"], [])

    def test_no_guess_when_default_is_missing_or_out_of_scope(self):
        likely = self.tip("refs/remotes/origin/main", 2)
        self.tip("refs/remotes/unrelated/base", 4)
        for target in (None, "refs/remotes/origin/unavailable", "refs/remotes/unrelated/base"):
            if target:
                self.git("symbolic-ref", "refs/remotes/origin/HEAD", target)
            result = branches.discover(self.root, self.scanned)
            self.assertIsNone(result["default"])
            self.assertEqual(result["candidates"], [{"ref": "refs/remotes/origin/main", "rev": likely}])
            self.assertTrue(result["issues"])

    def test_omissions_count_distinct_tips_in_stable_recency_order(self):
        revisions = [self.tip(f"refs/heads/work/{day}", day) for day in range(2, 15)]
        self.git("update-ref", "refs/remotes/origin/duplicate", revisions[0])
        result = branches.discover(self.root, self.scanned)
        self.assertEqual([r["rev"] for r in result["candidates"]], revisions[::-1][:10])
        self.assertEqual(result["omitted"], 3)
        self.assertEqual(branches.discover(self.root, self.scanned), result)

    def test_unsafe_labels_and_non_commit_refs_are_not_repeated(self):
        self.tip("refs/remotes/origin/hidden;command", 6)
        self.tip("refs/heads/placeholder-token-private", 7)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/hidden;command")
        self.git("update-ref", "refs/remotes/origin/bad-type", self.tree)
        result = branches.discover(self.root, self.scanned)
        self.assertIsNone(result["default"])
        self.assertFalse(result["candidates"])
        self.assertTrue(result["issues"])
        for value in ("command", "placeholder", "bad-type"):
            self.assertNotIn(value, str(result))

    def test_metadata_failure_is_redacted_and_does_not_invent_tips(self):
        with patch.object(branches, "git", side_effect=ValueError("private details")):
            result = branches.discover(self.root, self.scanned)
        self.assertIsNone(result["default"])
        self.assertFalse(result["candidates"])
        self.assertTrue(result["issues"])
        self.assertNotIn("private details", str(result))

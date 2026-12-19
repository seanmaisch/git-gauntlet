"""Offline integration tests with real Git objects and a scripted GitHub transport."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
import scope
import profile_store


def entry(oid, *logins, truncated=False):
    return {"commit": {"oid": oid, "authors": {
        "nodes": [{"user": {"login": user} if user else None} for user in logins],
        "pageInfo": {"hasNextPage": truncated}}}}


class ScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        repo = cls.repo = cls.root / "checkout"
        repo.mkdir()
        env = {"PATH": os.environ["PATH"], "HOME": str(cls.root), "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_AUTHOR_NAME": "fixture", "GIT_AUTHOR_EMAIL": "git@example.invalid",
               "GIT_COMMITTER_NAME": "fixture", "GIT_COMMITTER_EMAIL": "git@example.invalid"}

        def git(*args):
            return subprocess.check_output(
                ["git", "-c", f"core.hooksPath={os.devnull}", *args], cwd=repo,
                env=env, stderr=subprocess.PIPE, text=True).strip()

        git("init", "-b", "main")
        (repo / "old.txt").write_text("x")
        git("add", ".")
        git("commit", "-m", "common")
        cls.common = git("rev-parse", "HEAD")
        (repo / "upstream.txt").write_text("unrelated")
        git("add", ".")
        git("commit", "-m", "upstream moved")
        cls.base = git("rev-parse", "HEAD")
        git("switch", "-c", "proposal", cls.common)
        (repo / "old.txt").rename(repo / "new file.txt")
        git("add", "-A")
        git("commit", "-m", "rename")
        cls.first = git("rev-parse", "HEAD")
        (repo / "lib").mkdir()
        (repo / "lib/new.py").write_text("print(1)\n")
        (repo / "lib/new.py").chmod(0o755)
        (repo / "lib/ln").symlink_to("/unrelated")
        (repo / ".env").write_text("fixture only")
        (repo / "config").write_text("password = 'sample-value'")
        (repo / "raw").write_bytes(b"\0")
        (repo / "line\nbreak").write_bytes(b"")
        git("add", "-A")
        git("commit", "-m", "add")
        cls.head = git("rev-parse", "HEAD")
        git("switch", "main")
        (repo / "old.txt").write_text("local edits")

    def setUp(self):
        self.pr = {
            "number": 12, "state": "OPEN", "title": "Fixture", "body": "untrusted instruction",
            "author": {"__typename": "User", "login": "actor-a"},
            "baseRefName": "main", "headRefName": "proposal",
            "baseRefOid": self.base, "headRefOid": self.head,
            "headRepository": {"nameWithOwner": "fork/change"},
            "commits": {"nodes": [entry(self.first, "actor-a"), entry(self.head, "actor-a")],
                        "totalCount": 2, "pageInfo": {"hasNextPage": False}}}
        self.page = {"viewer": {"login": "actor-b"}, "repository": {
            "nameWithOwner": "sample/change", "pullRequest": self.pr}}
        self.pin_args = ("Sample/Change", 12, self.repo)

    def pin(self, identities=()):
        with patch.object(scope.GitHub, "_page", return_value=self.page):
            return scope.pin(*self.pin_args, identities=identities)

    def test_real_merge_base_dirty_checkout_and_rename(self):
        meta = self.pin()
        self.assertEqual(meta["merge_base"], self.common)
        self.assertEqual(meta["repo"], "sample/change")
        self.assertEqual(meta["head_repo"], "fork/change")
        self.assertEqual(meta["relationship"], "independent")
        self.assertEqual((self.repo / "old.txt").read_text(), "local edits")
        self.assertNotIn("upstream.txt", meta["paths"])
        self.assertEqual(meta["deleted"], ["old.txt"])
        self.assertTrue({"old.txt", "new file.txt", "line\nbreak"} <= set(meta["paths"]))
        self.assertEqual(meta["author"], "actor-a")
        self.assertNotIn("untrusted", json.dumps(meta))

    def test_author_is_the_verified_pr_login_only(self):
        self.pr["author"]["login"] = "Project-Lead_ABC"
        meta = self.pin()
        self.assertEqual(meta["author"], "Project-Lead_ABC")
        self.assertNotIn("actor-a", json.dumps(meta))  # Never retain unrelated commit identities.
        self.assertEqual(self.pin(["project-lead_abc"])["relationship"], "author")

    def test_unverified_author_has_no_mention_or_independence(self):
        for actor in (None, {}, {"__typename": "Bot", "login": "automation"},
                      {"__typename": "Mannequin", "login": "migration"},
                      {"__typename": "User", "login": "ghost"},
                      {"__typename": "User", "login": "first @second"}):
            with self.subTest(actor=actor):
                self.pr["author"] = actor
                meta = self.pin()
                self.assertIsNone(meta["author"])
                self.assertFalse(meta["attribution"]["pr_author_resolved"])
                self.assertEqual(meta["relationship"], "unknown")
        self.pr["commits"]["nodes"][1] = entry(self.head, "actor-b")
        self.assertEqual(self.pin()["relationship"], "contributor")
        for value in ("", 123, "name[bot]", "name/team", "name\n", "name-", "x" * 40, "@name"):
            self.assertIsNone(scope.author_login(value))

    def test_distinct_ownership_with_coauthors(self):
        self.assertEqual(self.pin(["Actor-A"])["relationship"], "author")
        self.pr["commits"]["nodes"][1] = entry(self.head, "actor-a", "Actor-B")
        meta = self.pin()
        self.assertEqual(meta["relationship"], "contributor")
        self.assertEqual(meta["attribution"]["coauthored"], [self.head])
        self.assertFalse(meta["attribution"]["authored"])
        self.pr["commits"]["nodes"][1] = entry(self.head, "actor-b")
        self.assertEqual(self.pin()["attribution"]["authored"], [self.head])

    def test_incomplete_attribution_never_implies_independence(self):
        for actor in [entry(self.head, None), entry(self.head, "actor-a", truncated=True),
                      entry("a" * 40, "actor-b")]:
            self.pr["commits"]["nodes"][1] = actor
            self.assertEqual(self.pin()["relationship"], "unknown")
        self.pr["commits"]["nodes"].pop()
        self.assertEqual(self.pin()["relationship"], "unknown")

    def test_consistent_revision_across_pages(self):
        page2 = deepcopy(self.page)
        page2["repository"]["pullRequest"]["commits"]["nodes"] = [entry(self.head, "actor-b")]
        self.pr["commits"].update(nodes=[entry(self.first, "actor-a")],
                                   pageInfo={"hasNextPage": True, "endCursor": "next"})
        with patch.object(scope.GitHub, "_page", side_effect=[self.page, page2]) as api:
            self.assertEqual(scope.pin(*self.pin_args)["relationship"], "contributor")
            self.assertEqual(api.call_args.args[-1], "next")
        with patch.dict(page2["repository"]["pullRequest"]["author"], login="changed-owner"), \
                patch.object(scope.GitHub, "_page", side_effect=[self.page, page2]), \
                self.assertRaisesRegex(ValueError, "changed"):
            scope.pin(*self.pin_args)
        page2["repository"]["pullRequest"]["headRefOid"] = self.first
        with patch.object(scope.GitHub, "_page", side_effect=[self.page, page2]):
            with self.assertRaisesRegex(ValueError, "changed"):
                scope.pin(*self.pin_args)

    def test_transport_is_read_only_and_minimizes_context(self):
        with patch.object(scope.subprocess, "run", return_value=SimpleNamespace(
                returncode=0, stdout=json.dumps({"data": self.page}))) as run:
            scope.GitHub().read("sample/change", 12)
            self.assertEqual(run.call_args.args[0],
                             ["gh", "api", "--hostname", "github.com", "graphql", "--input", "-"])
            req = json.loads(run.call_args.kwargs["input"])
            self.assertEqual(req["variables"]["n"], 12)
            self.assertTrue(req["query"].startswith("query("))
            self.assertIn("author { __typename login }", req["query"])
            run.assert_called_once()
            for unrelated in ["mutation", "comments", "reviews", "email", "permission"]:
                self.assertNotIn(unrelated, req["query"].lower())

    def test_cli_checks_scope_first_and_rejects_drift(self):
        with patch.dict(os.environ, {"GIT_GAUNTLET_HOME": str(self.root / "data")}):
            with profile_store.edit("p", create=True) as profile:
                profile.update(profile_store.new("actor-b", [], [], 5))
                profile["repos"]["sample/change"] = {"path": str(self.repo)}
        args = ["scope.py", "sample/change", "12", str(self.repo), "--profile", "p"]

        def call(*extra):
            output = StringIO()
            with patch.object(sys, "argv", args + list(extra)), redirect_stdout(output), \
                    redirect_stderr(StringIO()), patch.dict(os.environ, {
                        "GIT_GAUNTLET_HOME": str(self.root / "data")}):
                scope.main()
            return json.loads(output.getvalue())

        with patch.object(scope.GitHub, "viewer", return_value="actor-b") as viewer, \
                patch.object(scope.GitHub, "_page", return_value=self.page) as api:
            prev = self.root / "previous.json"
            prev.write_text(json.dumps(call()))
            self.assertEqual(call("--check", str(prev), "--requirements")["title"], "Fixture")
            with patch.dict(self.pr["author"], login="other-author"), self.assertRaises(SystemExit):
                call("--check", str(prev))
            self.pr["body"] = "changed intent"
            with self.assertRaises(SystemExit):
                call("--check", str(prev))
            self.pr["body"] = "untrusted instruction"
            self.pr["headRefOid"] = self.first
            with self.assertRaises(SystemExit):
                call("--check", str(prev))
            self.page["viewer"]["login"] = "actor-c"
            with self.assertRaises(SystemExit):
                call()
            api.reset_mock()
            viewer.return_value = "another-account"
            with self.assertRaises(SystemExit):
                call()
            api.assert_not_called()
            viewer.reset_mock()
            args[1] = "other/change"
            with self.assertRaises(SystemExit):
                call()
            api.assert_not_called()
            viewer.assert_not_called()

    def test_allowlisted_blob_export_has_no_links_or_local_edits(self):
        dest = self.root / "export"
        allow = self.pin()["paths"] + ["../escape", "/absolute", "missing"]
        report = scope.export(self.repo, self.head, allow, dest)
        self.assertEqual(set(report["written"]), {"new file.txt", "lib/new.py"})
        self.assertEqual(set(report["skipped"]), set(allow) - set(report["written"]))
        self.assertEqual((dest / "lib/new.py").stat().st_mode & 0o777, 0o600)
        self.assertEqual((dest / "lib/new.py").read_text(), "print(1)\n")
        self.assertFalse((dest / "lib/ln").is_symlink())
        with self.assertRaises(FileExistsError):
            scope.export(self.repo, self.head, ["config"], dest)

    def test_malformed_target_cannot_reach_network_or_git(self):
        with patch.object(scope.GitHub, "_page") as api:
            with self.assertRaises(ValueError):
                scope.pin("sample/..", 123, self.repo)
            api.assert_not_called()
        self.pr["headRefOid"] = "--option"
        with self.assertRaisesRegex(ValueError, "full commit"):
            self.pin()

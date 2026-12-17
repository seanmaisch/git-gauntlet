"""Exercise the shipped CLI via isolated local Git repositories. No live accounts."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "shared/scripts"
sys.path.insert(0, str(SCRIPTS))
import profile_scan as scan
import profile_store as store


class Profiles(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "state"
        env = patch.dict(os.environ, GIT_GAUNTLET_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.repo = self.root / "fixture"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "someone@example.invalid")
        self.add("runtime.go", "package runtime\n", "Initial baseline", "2015-01-01T00:00:00Z")
        self.add("worker.py", "ok = 1\n",
                 "Revert a regression\n\nCo-authored-by: Test <local@example.invalid>")
        self.sha = self.add("package.json", json.dumps({
            "dependencies": {"demo": "^2.0", "hidden": "https://redacted.invalid/name"},
            "devDependencies": {"suite": "3.1"}}))

    def git(self, *args, env=None):
        safe = dict(PATH=os.environ["PATH"], HOME=str(self.root),
                    GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                    GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0",
                    **(env or {}))
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args],
                                       cwd=self.repo, env=safe, text=True).strip()

    def add(self, name, text, subject="Update", date=None):
        (self.repo / name).write_text(text)
        self.git("add", "--", name)
        self.git("commit", "-qm", subject, env={
            "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date} if date else {})
        return self.git("rev-parse", "HEAD")

    def call(self, *args, stdin="", error=False):
        if isinstance(stdin, dict):
            stdin = json.dumps(stdin)
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "profile.py"), *args],
                                text=True, capture_output=True, input=stdin)
        if error:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def ready(self, profile="one", repo="a/project", rev=None):
        rev = rev or self.sha
        self.call(profile, "approve", repo, "--path", str(self.repo), "--confirmed")
        self.call(profile, "scan", repo, "--rev", rev)
        with self.assertRaises(ValueError):
            store.require_ready(profile, [repo])
        data = {"rev": rev, "areas": {k: {"status": "not-found",
                "summary": "No evidence in fixture tree"} for k in store.AREAS}}
        data["areas"]["stack"] = {"status": "observed", "summary": "Python worker",
                                  "paths": ["worker.py"]}
        self.call(profile, "assess", repo, stdin=data)
        store.require_ready(profile, [repo], {repo: rev})

    def test_isolation_setup_aliases_and_reset(self):
        self.assertEqual(self.call("one", "init", "--login", "one", "--org", "a")["years"], 5)
        self.call("two", "init", "--login", "two", "--org", "b", "--years", "2")
        self.call("one", "email", "--confirmed", stdin="local@example.invalid")
        suggestion = self.call("one", "candidate", "a/project", "--path", str(self.repo), "--confirmed")
        self.assertIn("coauthor", suggestion["contributions"])
        self.assertFalse(store.load("one")["repos"])
        self.ready()
        first_checkout = self.repo
        self.repo = self.root / "separate"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Other")
        self.git("config", "user.email", "other@example.invalid")
        self.add("worker.py", "mode = 2\n")
        second_revision = self.add("component.swift", "let mode = 2\n")
        self.ready("two", "b/other", second_revision)
        self.repo = first_checkout
        self.assertEqual(store.require_scope("one", "A/Project", str(self.repo), "ONE"), "one")
        for arguments in [("one", "a/project", str(self.repo), "two"),
                          ("one", "a/project", str(self.root), "one"), ("two", "a/project", str(self.repo))]:
            with self.assertRaises(ValueError):
                store.require_scope(*arguments)
        self.call("one", "scan", "b/other", "--rev", self.sha, error=True)
        self.call("one", "suggest", "b", error=True)
        self.call("../bad", "init", "--login", "x", error=True)
        self.assertEqual(store.location("one").stat().st_mode & 0o777, 0o600)
        self.assertEqual(store.location("one").parent.stat().st_mode & 0o777, 0o700)
        raw = store.location("one").read_text()
        for excluded in ("@example.invalid", "redacted.invalid", "ok = 1", "Revert a regression"):
            self.assertNotIn(excluded, raw)
        first = self.call("one", "show", "a/project")["scan"]
        second = self.call("two", "show", "b/other")["scan"]
        self.assertEqual(first["packages"]["package.json"]["demo"], "^2.0")
        self.assertEqual(first["packages"]["package.json"]["hidden"], "inspect")
        self.assertIn("Python", first["touched_languages"])
        self.assertNotIn("Go", first["touched_languages"])
        self.assertIn("Go", first["languages"])
        self.assertIn("revert", first["history_signals"])
        self.assertEqual(second["touched_languages"], {})
        self.assertNotIn("Go", second["languages"])
        self.assertIn("Swift", second["languages"])
        self.assertNotIn("Swift", first["languages"])
        self.call("one", "reset", error=True)
        self.call("one", "reset", "--confirmed")
        self.assertFalse(store.location("one").exists())
        store.require_ready("two", ["b/other"])

    def test_fact_refresh_resumption_and_lesson_controls(self):
        self.call("one", "init", "--login", "one")
        self.ready()
        lesson = {"rev": self.sha, "lesson": "Favor local defaults", "applies": "fixture",
                  "evidence": "worker.py"}
        self.call("one", "lesson", "a/project", "local", stdin=lesson, error=True)
        self.assertFalse(self.call("one", "show", "a/project")["lessons"])
        self.call("one", "lesson", "a/project", "local", "--confirmed", stdin=lesson)
        self.add("service.rs", "fn main() {}")
        new = self.add("package.json", '{"dependencies":{"new":"1.4.0"}}')
        with self.assertRaises(ValueError):
            store.require_ready("one", ["a/project"], {"a/project": new})
        result = self.call("one", "scan", "a/project", "--rev", new)
        self.assertIn("Rust", result["new_languages"])
        self.assertIn("package.json", result["changed_manifests"])
        self.assertEqual(set(result["remaining"]), {"stack", "tooling"})
        self.call("one", "assess", "a/project", stdin={"rev": self.sha, "areas": {
            "stack": {"status": "not-found", "summary": "stale"}}}, error=True)
        self.call("one", "assess", "a/project", stdin={"rev": new, "areas": {
            "stack": {"status": "observed", "paths": ["missing"], "summary": "bad"}}}, error=True)
        self.call("one", "assess", "a/project", stdin={"rev": new, "areas": {
            "stack": {"status": "observed", "paths": ["service.rs"], "summary": "Rust service"}}})
        self.assertEqual(self.call("one", "status")["repositories"]["a/project"]["remaining"], ["tooling"])
        self.call("one", "assess", "a/project", stdin={"rev": new, "areas": {
            "tooling": {"status": "limited", "summary": "No local build environment"}}})
        store.require_ready("one", ["a/project"], {"a/project": new})
        entry = self.call("one", "show", "a/project")
        self.assertEqual(entry["lessons"]["local"]["rev"], self.sha)
        self.assertEqual(entry["scan"]["packages"]["package.json"], {"new": "1.4.0"})
        self.call("one", "forget-lesson", "a/project", "local", "--confirmed")
        self.assertFalse(self.call("one", "show", "a/project")["lessons"])
        self.call("one", "forget-area", "a/project", "stack", "--confirmed")
        with self.assertRaises(ValueError):
            store.require_ready("one", ["a/project"])
        self.call("one", "forget", "a/project", "--confirmed")
        self.assertFalse(self.call("one", "status")["repositories"])

    def test_suggestions_use_only_approved_metadata(self):
        data = store.new("one", [], ["group"], 5)
        data["aliases"] = [scan.fingerprint(data, "alias@example.invalid")]
        seen = []

        def github(endpoint, **args):
            seen.append((endpoint, args))
            if endpoint == "search/issues":
                items = [{"repository_url": "https://api.github.com/repos/group/a", "number": 3}]
            elif "Co-authored-by" in args["q"]:
                items = [
                    {"repository": {"full_name": f"group/{slug}"}, "sha": "a" * 40,
                     "commit": {"message": f"Update\n\nCo-authored-by: Test <{address}>"}} for slug, address in
                    (("b", "alias@example.invalid"), ("c", "12+one@users.noreply.github.com"),
                     ("d", "unrelated@example.invalid"))]
            else:
                items = [{"repository": {"full_name": "group/e"}, "sha": "e" * 40}]
            return {"items": items, "total_count": len(items), "incomplete_results": True}

        with patch.object(scan, "github", github):
            with self.assertRaises(ValueError):
                scan.suggestions(data, "other")
            self.assertFalse(seen)
            result = scan.suggestions(data, "group")
        self.assertEqual(set(result["suggestions"]), {"group/a", "group/b", "group/c", "group/e"})
        self.assertTrue(result["limitations"])
        self.assertTrue(all(args["q"].startswith("org:group ") for _, args in seen))
        self.assertNotIn("example.invalid", str(seen))

    def test_history_handles_empty_and_merge_commits(self):
        self.git("commit", "--allow-empty", "-qm", "Empty")
        self.git("checkout", "-qb", "topic")
        self.add("new.sh", "exit 0")
        self.git("checkout", "-q", "-")
        self.add("name\nwith-space.py", "pass\n")
        self.git("merge", "--no-ff", "-qm", "merge", "topic")
        data = store.new("one", [], [], 5)
        data["aliases"] = [scan.fingerprint(data, "someone@example.invalid")]
        record = scan.history(data, self.repo, self.git("rev-parse", "HEAD"))
        self.assertEqual(set(record["touched_languages"]), {"Python", "Shell"})

    def test_private_root_and_pinned_tree(self):
        self.home.mkdir(mode=0o755)
        self.home.chmod(0o755)
        self.call("one", "init", "--login", "test", error=True)
        self.home.chmod(0o700)
        self.call("one", "init", "--login", "test")
        self.call("one", "approve", "x/repo", "--path", str(self.repo), error=True)
        self.call("one", "approve", "x/repo", "--path", str(self.repo), "--confirmed")
        self.call("one", "scan", "x/repo", "--rev", "HEAD", error=True)
        (self.repo / "package.json").write_text("not valid JSON")
        self.call("one", "scan", "x/repo", "--rev", self.sha)
        self.assertEqual(self.call("one", "show", "x/repo")["scan"]["parser_gaps"], [])

    def test_automatic_concurrency_and_legacy_caps(self):
        fresh = self.call("one", "init", "--login", "one")
        self.assertEqual(fresh["preferences"], {"mode": "adaptive", "limit": "auto"})
        mode = self.call("one", "preferences", "--mode", "full", "--confirmed")
        self.assertEqual(mode["preferences"], {"mode": "full", "limit": "auto"})
        self.assertNotIn("limit", store.load("one")["preferences"])
        self.call("one", "preferences", "--limit", "2", "--confirmed")
        saved = self.call("one", "preferences", "--mode", "adaptive", "--confirmed")
        self.assertEqual(saved["preferences"], {"mode": "adaptive", "limit": 2})
        self.call("one", "preferences", "--limit", "auto", error=True)
        self.call("one", "preferences", "--limit", "101", "--confirmed", error=True)
        self.assertEqual(self.call("one", "status")["preferences"]["limit"], 2)
        self.call("one", "preferences", "--limit", "auto", "--confirmed")
        self.assertEqual(self.call("one", "status")["preferences"]["limit"], "auto")
        self.assertNotIn("limit", store.load("one")["preferences"])

    def test_reviewer_limit_validation(self):
        for value in (1, "2", "100", 100):
            self.assertEqual(store.reviewer_limit(value), int(value))
        for value in (True, False, 1.0, None, -1, 0, 101, "2.0", "1_0", "AUTO", " 3"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                store.reviewer_limit(value)

    def test_personal_attribution_and_preferences(self):
        self.call("one", "init", "--login", "one")
        self.call("one", "email", "--confirmed", stdin="local@example.invalid")
        status = self.call("one", "preferences", "--mode", "full",
                           "--limit", "3", "--confirmed")
        self.assertEqual(status["preferences"], {"mode": "full", "limit": 3})
        self.call("one", "preferences", "--limit", "0", "--confirmed", error=True)
        self.ready()
        record = {"status": "observed", "summary": "Worker warm-up",
                  "personal": "Coauthored the worker", "commits": [self.sha]}
        data = {"rev": self.sha, "areas": {"history": record}}
        self.call("one", "assess", "a/project", stdin=data, error=True)
        record["commits"] = [self.git("rev-parse", "HEAD^")]
        self.call("one", "assess", "a/project", stdin=data)
        self.assertEqual(self.call("one", "show", "a/project")["areas"]["history"]["personal"],
                         record["personal"])
        self.call("one", "clear-emails", "--confirmed")
        with self.assertRaises(ValueError):
            store.require_ready("one", ["a/project"])

    def test_unmerged_pr_metadata(self):
        data = store.new("one", ["alias"], [], 5)
        commit = {"oid": self.sha, "authoredDate": scan.now(),
                  "authors": {"pageInfo": {"hasNextPage": False},
                              "nodes": [{"user": {"login": "other"}}, {"user": {"login": "alias"}}]}}
        pr = {"createdAt": scan.now(), "author": {"login": "other"},
              "commits": {"pageInfo": {"hasNextPage": True}, "nodes": [{"commit": commit}]}}
        mocked = {"data": {"repository": {"nameWithOwner": "A/Project", "pullRequest": pr}}}
        with patch.object(scan, "github", return_value={"login": "one"}), \
                patch.object(scan, "_read_github", return_value=mocked) as runner:
            response = scan.candidate_pr(data, "a/project", 8)
        self.assertEqual(response["contributions"], {"coauthor": self.sha})
        self.assertTrue(response["incomplete"])
        query = " ".join(runner.call_args.args[0])
        for field in ("reviews", "comments", "body", "email"):
            self.assertNotIn(field, query)

    def test_preserves_private_profiles_on_both_install_updates(self):
        installer = SCRIPTS.parents[1] / "install.py"
        user = self.root / "user"
        install = [sys.executable, "-B", str(installer), "both", "--home", str(user)]
        subprocess.run(install, capture_output=True, check=True)
        self.call("one", "init", "--login", "one")
        self.ready()
        original = store.location("one").read_bytes()
        subprocess.run([*install, "--update"], capture_output=True, check=True)
        for platform in (".agents", ".claude"):
            skill = user / platform / "skills/git-gauntlet"
            result = subprocess.check_output([sys.executable, "-B", str(skill / "scripts/profile.py"),
                                              "one", "status"])
            self.assertEqual(json.loads(result)["repositories"]["a/project"]["rev"], self.sha)
            self.assertFalse(list(skill.rglob("one.json")))
        self.assertEqual(store.location("one").read_bytes(), original)

    def test_unreachable_ordinary_commit_invalidates_personal_history(self):
        self.git("checkout", "--orphan", "clean-base", "-q")
        self.git("commit", "-qm", "Baseline")
        baseline = self.git("rev-parse", "HEAD")
        feature = self.add("feature.py", "flag = True\n", "Feature")
        self.call("one", "init", "--login", "one")
        self.call("one", "email", "--confirmed", stdin="someone@example.invalid")
        self.ready(rev=feature)
        payload = {"rev": feature, "areas": {"history": {"status": "observed",
                   "summary": "Flag delivery", "commits": [feature],
                   "personal": "Contributed the feature flag"}}}
        self.call("one", "assess", "a/project", stdin=payload)
        self.assertEqual(self.call("one", "show", "a/project")["scan"]["inspect_commits"], [])
        result = self.call("one", "scan", "a/project", "--rev", baseline)
        self.assertIn("history", result["revisit"])
        entry = self.call("one", "show", "a/project")
        self.assertEqual(entry["scan"]["inspect_commits"], [])
        self.assertNotIn("history", entry["areas"])
        payload["rev"] = baseline
        self.call("one", "assess", "a/project", stdin=payload, error=True)

    def test_same_sha_rescan_expires_commit_evidence_at_lookback_boundary(self):
        self.call("one", "init", "--login", "one")
        self.call("one", "email", "--confirmed", stdin="someone@example.invalid")
        self.ready()
        payload = {"rev": self.sha, "areas": {
            "product": {"status": "observed", "commits": [self.sha],
                        "summary": "Supported dependency", "personal": "Declared the version"},
            "history": {"status": "observed", "commits": [self.sha],
                        "summary": "Manifest added"}}}
        self.call("one", "assess", "a/project", stdin=payload)
        data = store.load("one")
        self.assertFalse(store.refresh(data, "a/project", self.sha)["revisit"])
        with patch.object(store, "since", return_value="2099-01-01"):
            with self.assertRaises(ValueError):
                store.require_ready("one", ["a/project"], {"a/project": self.sha})
        with patch.object(scan, "since", return_value="2099-01-01"):
            result = store.refresh(data, "a/project", self.sha)
        self.assertEqual(set(result["revisit"]), {"product", "history"})
        self.assertFalse(data["repos"]["a/project"]["scan"]["contributions"])

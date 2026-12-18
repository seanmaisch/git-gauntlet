"""Discovery across two installed clients and a shared, disposable profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Discovery(unittest.TestCase):
    def setUp(self):
        trial = tempfile.TemporaryDirectory()
        self.addCleanup(trial.cleanup)
        self.home = Path(trial.name).resolve()
        self.repo = self.home / "source"
        self.repo.mkdir()
        self.env = dict(HOME=str(self.home), PATH=os.environ["PATH"],
                        GIT_GAUNTLET_HOME=str(self.home / "private"),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
        subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "both", "--home",
                        str(self.home)], env=self.env, capture_output=True, check=True)
        self.git("init", "-q", "-b", "catalog")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "test@example.invalid")
        (self.repo / "README.md").write_text("Sample component\n")
        self.start = self.commit()
        self.git("update-ref", "refs/remotes/origin/catalog", self.start)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/catalog")
        self.run_cli("init", "--login", "example")
        self.key = "demo/component"
        self.run_cli("approve", self.key, "--path", str(self.repo), "--confirmed")
        self.run_cli("scan", self.key, "--rev", self.start)
        self.file = self.home / "private/profiles/fixture.json"

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, env=self.env,
                                       stderr=subprocess.PIPE, text=True).strip()

    def commit(self, pointer=None):
        self.git("add", "-A")
        if pointer:
            self.git("update-index", "--add", "--cacheinfo", "160000," + pointer + ",library")
        self.git("commit", "-qm", "Fixture revision")
        return self.git("rev-parse", "HEAD")

    def run_cli(self, *args, claude=False, payload=None, fails=False):
        directory = self.home / (".claude" if claude else ".agents") / "skills/git-gauntlet/scripts"
        result = subprocess.run([sys.executable, "-B", str(directory / "profile.py"), "fixture",
                                 *args], cwd=self.home, env=self.env, capture_output=True,
                                input=json.dumps(payload), text=True)
        if fails:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_compare_other_branch_is_read_only_and_requires_matching_tip(self):
        self.git("switch", "-qc", "feature/reader")
        (self.repo / "app.py").write_text("def start(): pass\n")
        other = self.commit()
        self.git("switch", "-q", "catalog")
        snapshot = self.file.read_bytes()
        result = self.run_cli("context", self.key, "--compare", other, claude=True)
        self.assertEqual(result["rev"], self.start)
        self.assertEqual(result["comparison"]["languages"], ["Python"])
        self.assertNotIn("Python", self.run_cli("show", self.key)["scan"]["languages"])
        self.git("branch", "-D", "feature/reader")
        self.run_cli("context", self.key, "--compare", other, fails=True)
        self.run_cli("context", self.key, "--compare", self.start, fails=True)
        self.run_cli("context", "demo/unapproved", fails=True)
        self.assertEqual(snapshot, self.file.read_bytes())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.start)

    def link(self):
        (self.repo / ".gitmodules").write_text(
            '[submodule "library"]\n path = library\n url = ../dependency.git\n')
        return self.commit("1" * 40)

    def test_approval_is_dynamic_and_never_follows_a_submodule(self):
        revision = self.link()
        report = self.run_cli("scan", self.key, "--rev", revision)
        link = report["context"]["submodules"]["links"][0]
        self.assertEqual(link, {"path": "library", "commit": "1" * 40,
                                "target": "demo/dependency", "approved": False})
        self.assertNotIn("dependency", self.file.read_text())
        self.assertNotIn("refs/heads/", self.file.read_text())
        child = self.home / "separate"
        self.git("init", "-q", str(child))
        key = "demo/dependency"
        self.run_cli("approve", key, "--path", str(child), "--confirmed", claude=True)
        self.assertTrue(self.run_cli("context", self.key)["submodules"]["links"][0]["approved"])
        self.assertNotIn("scan", self.run_cli("show", key))
        self.run_cli("forget", key, "--confirmed")
        self.assertFalse(self.run_cli("context", self.key)["submodules"]["links"][0]["approved"])
        self.assertFalse((self.repo / "library/.git").exists())

    def test_pointer_only_change_reopens_architecture(self):
        revision = self.link()
        self.run_cli("scan", self.key, "--rev", revision)
        self.run_cli("assess", self.key, payload={"rev": revision, "areas": {"architecture": {
            "status": "observed", "summary": "A dependency is pinned.", "paths": [".gitmodules"]}}})
        self.assertFalse(self.run_cli("scan", self.key, "--rev", revision)["revisit"])
        changed = self.commit("2" * 40)
        self.assertEqual(self.git("diff", "--name-only", revision, changed), "library")
        self.assertEqual(self.run_cli("scan", self.key, "--rev", changed)["revisit"], ["architecture"])

    def test_losing_last_omitted_pointer_reopens_architecture(self):
        self.git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",unusual\npath")
        self.git("commit", "-qm", "Add a withheld pointer")
        revision = self.git("rev-parse", "HEAD")
        report = self.run_cli("scan", self.key, "--rev", revision)
        self.assertEqual(report["context"]["submodules"]["omitted"], 1)
        self.run_cli("assess", self.key, payload={"rev": revision, "areas": {"architecture": {
            "status": "limited", "summary": "A dependency requires investigation."}}})
        self.assertIn("architecture", self.run_cli("scan", self.key, "--rev", self.start)["revisit"])

    def test_moved_checkout_fails_before_git_is_invoked(self):
        from unittest.mock import patch
        sys.path.insert(0, str(ROOT / "shared/scripts"))
        self.addCleanup(sys.path.pop, 0)
        import profile_store
        profile = json.loads(self.file.read_text())
        other = self.repo.rename(self.home / "other")
        self.repo.symlink_to(other, target_is_directory=True)
        with patch.object(profile_store, "checkout") as probe:
            with self.assertRaises(ValueError):
                profile_store.context(profile, self.key)
            probe.assert_not_called()

    def test_gaps_and_maturity_survive_across_clients_then_expire(self):
        prompt = "Confirm the supported interactions with the project owner."
        product = dict(status="limited", summary="Only a heading describes the interface.",
                       paths=["README.md"], maturity="scaffold", next_check=prompt)
        self.run_cli("assess", self.key, payload={"rev": self.start, "areas": {"product": product}})
        status = self.run_cli("status", claude=True)["repositories"][self.key]
        self.assertEqual(status["maturity"], "scaffold")
        self.assertEqual(status["limitations"], ["product"])
        self.assertEqual(status["gaps"]["product"]["next_check"], prompt)
        (self.repo / "reader.py").write_text("print('fixture')\n")
        next_rev = self.commit()
        self.assertIn("product", self.run_cli("scan", self.key, "--rev", next_rev, claude=True)["revisit"])
        status = self.run_cli("status")["repositories"][self.key]
        self.assertEqual(status["maturity"], "unknown")
        self.assertIn("product", status["remaining"])

    def test_reject_uncited_or_unrelated_classifications_and_sensitive_followups(self):
        initial = self.file.read_bytes()
        for area, values in (("product", {"maturity": "production"}),
                             ("product", {"maturity": "probably", "paths": ["README.md"]}),
                             ("product", {"next_check": "read https://private.invalid/"}),
                             ("tests", {"maturity": "prototype", "paths": ["README.md"]}),
                             ("product", {"status": "not-found", "next_check": "Search again."})):
            item = {"status": "limited", "summary": "Insufficient evidence.", **values}
            self.run_cli("assess", self.key, payload={"rev": self.start, "areas": {area: item}}, fails=True)
        self.assertEqual(initial, self.file.read_bytes())

    def test_earlier_assessments_remain_readable(self):
        legacy = dict(status="limited", summary="No operational configuration available.")
        self.run_cli("assess", self.key, payload={"rev": self.start, "areas": {"deployment": legacy}})
        status = self.run_cli("status", claude=True)["repositories"][self.key]
        self.assertEqual(status["gaps"]["deployment"]["reason"], legacy["summary"])
        self.assertIsNone(status["gaps"]["deployment"]["next_check"])
        self.assertEqual(status["maturity"], "unknown")

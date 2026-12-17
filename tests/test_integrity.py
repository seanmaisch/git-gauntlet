"""Exercise the Examiner's leads against immutable local objects, including removals."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))
import integrity
import profile_store
import scope


class IntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, {"GIT_GAUNTLET_HOME": str(root / "profile")})
        env.start()
        cls.addClassCleanup(env.stop)
        cls.pins = []
        with profile_store.edit("fixture", create=True) as profile:
            profile.update(profile_store.new("reviewer", [], [], 5))
            for repo in ("sample/api", "sample/client"):
                path = root / repo
                path.mkdir(parents=True)
                profile["repos"][repo] = {"path": str(path)}
                cls.pins.append(cls.pin(path, repo))

    @staticmethod
    def pin(root, repo):
        def git(*args):
            env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="")
            return subprocess.check_output(["git", "-c", f"core.hooksPath={os.devnull}",
                                            "-c", "user.name=test", "-c", "user.email=t@example.invalid", *args],
                                           cwd=root, env=env, text=True).strip()

        def commit(files):
            for name, value in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if value is None:
                    path.unlink()
                else:
                    path.write_text(value)
            git("add", "-A")
            git("commit", "-qm", "synthetic")
            return git("rev-parse", "HEAD")

        git("init", "-b", "main")
        base = commit({"tests/shared.py": "def test_one():\n    assert True\n",
                       "tests/[old].py": "def test_order():\n    assert ok\n",
                       "quota.spec.ts": "it('quota', () => expect(result).toBe(2))\n",
                       ".github/workflows/ci.yml": "run: pytest\n"})
        if repo.endswith("api"):
            head = commit({"tests/shared.py": "# removed\n", "tests/[old].py": None,
                           "quota.spec.ts": "it.only('quota', () => expect(result).toBeTruthy())\n",
                           ".github/workflows/ci.yml": "run: pytest -k synthetic_marker\n",
                           "tests/test_big.py": "a" * (integrity.MAX_BYTES + 100)})
        else:
            head = commit({"tests/shared.py": "def test_one():\n    assert value == 3\n"})
        (root / "tests/shared.py").write_text("@pytest.mark.skip\n")
        _, paths, _ = scope._compare(root, base, head)
        return dict(repo=repo, viewer="reviewer", merge_base=base, head=head, paths=paths)

    def test_pinned_leads_are_private_and_repo_specific(self):
        leads = integrity.leads("fixture", self.pins)
        self.assertEqual({(r["path"], r["signal"]) for r in leads}, {
            ("tests/[old].py", "test_file_deleted"), ("tests/shared.py", "tests_removed"),
            ("tests/shared.py", "assertions_removed"), ("tests/test_big.py", "manual_review"),
            ("quota.spec.ts", "assertions_relaxed"), ("quota.spec.ts", "tests_skipped_or_focused"),
            (".github/workflows/ci.yml", "test_selection_changed")})
        self.assertTrue(all(set(r) == {"repo", "path", "signal"} and r["repo"] == "sample/api"
                            for r in leads))
        self.assertNotIn("synthetic_marker", repr(leads))

    def test_budget_and_scope_are_explicit(self):
        with patch.object(integrity, "MAX_FILES", 1):
            self.assertEqual(integrity.leads("fixture", self.pins)[-1]["signal"], "manual_review_remaining")
        for delta in (dict(repo="sample/new"), dict(viewer="unknown"), dict(head="HEAD")):
            with self.assertRaises(ValueError):
                integrity.leads("fixture", [dict(self.pins[0], **delta)])


if __name__ == "__main__":
    unittest.main()

"""Blind comparisons from a synthetic Git history, including a hidden later fix."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))
import snapshot


class Snapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        root = cls.root = Path(work.name).resolve()
        env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="fixture", GIT_AUTHOR_EMAIL="git@example.invalid",
                   GIT_COMMITTER_NAME="fixture", GIT_COMMITTER_EMAIL="git@example.invalid")

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, env=env, text=True).strip()

        def commit():
            git("add", "-A")
            git("commit", "-qm", "Future solution details must stay hidden")
            return git("rev-parse", "HEAD")

        git("init", "-q", "-b", "base")
        (root / "rule.py").write_text("value = 1\n")
        (root / "context.txt").write_text("unchanged")
        (root / "old.txt").write_text("removed")
        (root / "nested").mkdir()
        (root / "nested/allow.py").write_text("old")
        common = commit()
        (root / "rule.py").write_text("unrelated change on the target")
        cls.base = commit()
        git("checkout", "-qb", "review", common)
        (root / "rule.py").write_text("value = 2\n")
        (root / "old.txt").unlink()
        (root / "notes").mkdir()
        (root / "notes/added.txt").write_text("")
        (root / "link").symlink_to("context.txt")
        (root / "nested/allow.py").unlink()
        (root / "nested").rmdir()
        (root / "nested").symlink_to("notes")
        for name, content in {
            "binary": b"\x00raw", "bad": b"\xff", "huge": b"a"*(snapshot.MAX_BLOB+1),
            "data": b'password="sample-value"', "pointer": b"version https://git-lfs.github.com/spec/v1",
            "contact": b"tester@example.invalid", "hint": b"answer key is...", "pid": cls.base.encode(),
            "local": str(root).encode(), "other": b"not selected",
        }.items():
            (root / name).write_bytes(content)
        for n in range(4):
            (root / f"part{n}").write_bytes(b"X"*snapshot.MAX_BLOB)
        commit()
        git("update-index", "--add", "--cacheinfo", "160000", common, "component")
        git("commit", "-qm", "module")
        cls.head = git("rev-parse", "HEAD")
        tree = git("rev-parse", "HEAD^{tree}")
        cls.cross = [git("commit-tree", tree, "-p", a, "-p", b, "-m", "mixed")
                     for a, b in ((cls.base, cls.head), (cls.head, cls.base))]
        (root / "rule.py").write_text("future fix")
        (root / "new.py").write_text("future fix")
        cls.future = commit()
        git("replace", cls.head, cls.future)
        (root / "rule.py").write_text("dirty local checkout")

    def packet(self, *names):
        return snapshot.build(self.root, self.base, self.head, list(names))

    def test_unique_merge_base_and_head_only_without_hidden_answers(self):
        with patch.dict(os.environ, {"GIT_DIR": "/missing", "GIT_INDEX_FILE": "/missing"}):
            packet = self.packet("rule.py", "context.txt", "old.txt", "notes/added.txt")
        self.assertEqual(packet, {
            "rule.py": {"before": "value = 1\n", "after": "value = 2\n"},
            "context.txt": {"before": "unchanged", "after": "unchanged"},
            "old.txt": {"before": "removed", "after": None},
            "notes/added.txt": {"before": None, "after": ""},
        })
        for hidden in (self.base, self.head, self.future, "future fix", "dirty local", str(self.root)):
            self.assertNotIn(hidden, json.dumps(packet))
        self.assertEqual((self.root / "rule.py").read_text(), "dirty local checkout")

    def test_refuse_unselected_missing_unchanged_and_unsafe_names(self):
        for names in ([], ["context.txt"], ["rule.py", "new.py"], ["rule.py", "rule.py"],
                      [str(n) for n in range(33)]):
            with self.subTest(files=names), self.assertRaises(ValueError):
                self.packet(*names)
        for name in ("../x", "/etc/test", "src//x", "src/./x", "x\\y", "*.txt", "[ab]", "a?b",
                     ".git/refs/main", "app/.env", "answers.json", "settings.py", "secret.txt",
                     "private.pem", "config/local", "AGENTS.md", "notes/solution.txt", "x"*257):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Select"):
                self.packet(name)

    def test_disallow_links_gitlinks_sensitive_and_binary_content(self):
        for name in ("link", "nested/allow.py", "component", "notes", "contact", "data", "hint",
                     "binary", "bad", "pointer", "pid", "local"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.packet("rule.py", name)

    def test_individual_and_aggregate_blob_limits(self):
        self.assertEqual(len(self.packet("part1")["part1"]["after"]), snapshot.MAX_BLOB)
        with self.assertRaises(ValueError):
            self.packet("huge")
        with self.assertRaises(ValueError):
            self.packet("part0", "part1", "part2", "part3")

    def test_nonunique_base_empty_and_unpinned_history(self):
        for base, head in (self.cross, (self.head, self.head), ("HEAD", self.head), (self.base, self.head[:8])):
            with self.subTest(base=base, head=head), self.assertRaises(ValueError):
                snapshot.build(self.root, base, head, ["rule.py"])

"""Synthetic gitlinks without child checkouts, remote access or credentials."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))
import module_links


def section(name, path, url):
    return f'[submodule "{name}"]\n path = "{path}"\n url = "{url}"\n'


class ModuleLinks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.child = "a" * len(self.git("hash-object", "--stdin", data=""))

    def git(self, *args, data=None):
        env = dict(PATH=os.environ["PATH"], HOME=str(self.root),
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
        return subprocess.check_output(["git", *args], cwd=self.root, input=data,
                                       text=True, env=env).strip()

    def revision(self, text=None, paths=("lib",), mode="100644"):
        tree = "".join(f"160000 commit {self.child}\t{path}\0" for path in paths)
        if text is not None:
            blob = self.git("hash-object", "-w", "--stdin", data=text)
            tree += f"{mode} blob {blob}\t.gitmodules\0"
        oid = self.git("mktree", "-z", "--missing", data=tree)
        return self.git("commit-tree", oid, "-m", "Synthetic tree")

    def inspect(self, rev, approved=()):
        return module_links.discover(self.root, rev, "group/app", approved)

    def test_pinned_only_no_checkout_or_override(self):
        text = section("vendor.lib", "lib", "https://github.com/Group/Library.git")
        old = self.revision(text)
        new = self.revision(section("lib", "lib", "../next.git"))
        self.git("update-ref", "HEAD", new)
        self.git("config", "submodule.vendor.lib.url", "https://github.com/group/other")
        (self.root / ".gitmodules").write_text("untracked")
        data = self.inspect(old, ["group/library"])
        self.assertEqual(data, dict(links=[dict(path="lib", commit=self.child,
                                                 target="group/library", approved=True)],
                                    omitted=0, issues=[]))
        self.assertFalse(self.inspect(old)["links"][0]["approved"])
        self.assertEqual(self.inspect(new)["links"][0]["target"], "group/next")
        self.assertFalse((self.root / "lib").exists())
        self.assertEqual((self.root / ".gitmodules").read_text(), "untracked")

    def test_safe_address_forms_and_partial_approval(self):
        text = (section("one", "first lib", "git@github.com:Group/One.git")
                + section("two", "second", "ssh://git@github.com/Another/Two")
                + section("three", "third", "../three.git"))
        rev = self.revision(text, ["first lib", "second", "third"])
        result = self.inspect(rev, ["group/three"])
        self.assertEqual([(r["target"], r["approved"]) for r in result["links"]],
                         [("group/one", False), ("another/two", False), ("group/three", True)])
        self.assertEqual(result["issues"], [])

    def test_unsupported_targets_stay_private_and_unapproved(self):
        urls = ["https://account:private@github.com/group/lib", "ssh://private@github.com/group/lib",
                "https://github.com.invalid/group/lib", "/private/lib", "../../group/lib.git",
                "https://github.com/group/lib?private", "https://github.com/group/..",
                "https://github.com/group/lib#private", "file:///private/lib"]
        paths = [f"lib{i}" for i in range(len(urls))]
        rev = self.revision("".join(section(p, p, u) for p, u in zip(paths, urls)), paths)
        data = self.inspect(rev, ["group/lib"])
        self.assertEqual(len(data["links"]), len(urls))
        self.assertTrue(data["issues"])
        self.assertTrue(all(r["target"] is None and not r["approved"] for r in data["links"]))
        self.assertNotRegex(json.dumps(data), r"private|github|group|account")

    def test_missing_malformed_or_ambiguous_configuration(self):
        base = section("a", "lib", "../one.git")
        for text in (None, "[submodule", base + " url = ../two.git\n", base + " path = other\n",
                     base + section("b", "lib", "../two.git"), base + "\x00hidden",
                     base + "[include]\n path = private\n", base + "#" * module_links.MAX_CONFIG):
            with self.subTest(length=len(text or "")):
                data = self.inspect(self.revision(text), ["group/one"])
                self.assertTrue(data["issues"])
                self.assertIsNone(data["links"][0]["target"])
                self.assertFalse(data["links"][0]["approved"])
                self.assertNotIn("private", json.dumps(data))

    def test_symlink_and_unmatched_declarations(self):
        text = section("a", "lib", "../one.git")
        symlink = self.inspect(self.revision(text, mode="120000"))
        self.assertTrue(symlink["issues"])
        self.assertIsNone(symlink["links"][0]["target"])
        orphan = self.inspect(self.revision(text, []))
        self.assertFalse(orphan["links"])
        self.assertTrue(orphan["issues"])
        self.assertEqual(self.inspect(self.revision(None, [])), dict(links=[], omitted=0, issues=[]))

    def test_withhold_unsafe_paths_and_truncate_discovery(self):
        paths = ["a\nprivate"] + [f"b{i}" for i in range(module_links.MAX_LINKS + 2)]
        data = self.inspect(self.revision(paths=paths))
        self.assertEqual(len(data["links"]), module_links.MAX_LINKS)
        self.assertEqual(data["omitted"], 3)
        self.assertTrue(data["issues"])
        self.assertNotIn("private", json.dumps(data))

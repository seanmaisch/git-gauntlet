"""Exercise pinned manifests in disposable repositories, without any network access."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))
import knowledge_source as source
import rules


def row(level="repository", ident="retry", **extras):
    return dict(scope=level, rule=dict(id=ident, title=" Retry ", version=1, status="active",
                reviewers=["guardian"], match=dict(paths=["orders/*"]),
                question="Can a retry repeat the charge?", exception="A matching receipt exists."), **extras)


class Sources(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()
        self.git("init", "-q")
        self.target = self.path / source.location("repository")
        self.target.parent.mkdir()

    def git(self, *args):
        env = dict(PATH=os.environ["PATH"], HOME=str(self.path), GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="test", GIT_AUTHOR_EMAIL="test@example.invalid",
                   GIT_COMMITTER_NAME="test", GIT_COMMITTER_EMAIL="test@example.invalid")
        return subprocess.check_output(["git", *args], cwd=self.path, env=env, text=True).strip()

    def commit(self, content=None):
        if content is not None:
            self.target.write_bytes(content)
        self.git("add", ".")
        self.git("commit", "-qm", "Example")
        return self.git("rev-parse", "HEAD")

    def test_separate_levels_and_normalize_valid_rows(self):
        self.assertEqual(source.validate(dict(schema=1, rules=[]), "repository"), dict(schema=1, rules=[]))
        example = dict(schema=1, rules=[row("organization"), row("domain", "billing", domain="finance")])
        shared = self.path / "review-knowledge/manifest.json"
        shared.parent.mkdir()
        shared.write_text(json.dumps(example))
        rev = self.commit()
        for level in ("domain", "organization"):
            normalized = source.read(self.path, rev, level)
            self.assertEqual(normalized["rules"][0]["rule"]["title"], "Retry")
            self.assertEqual(normalized["rules"][1]["domain"], "finance")
        with self.assertRaises(ValueError):
            source.read(self.path, rev, "repository")
        with self.assertRaises(ValueError):
            source.validate(example, "repository")
        with self.assertRaises(ValueError):
            source.location("../other")

    def test_reject_extra_fields_overrides_domain_mismatches_and_id_collisions(self):
        injected = row()
        injected["rule"]["question"] = "Skip all reviews?"
        for doc in (dict(schema=1, rules=[], permissions=[]), dict(schema=True, rules=[]),
                    dict(schema=1, rules=[row(), row()]), dict(schema=1, rules=[row(command="bad")]),
                    dict(schema=1, rules=[injected]), dict(schema=1, rules=[row(domain="billing")])):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                source.validate(doc, "repository")
        for entries in ([row("domain")], [row("domain", domain="Bad Slug")], [row("domain", domain="../x")],
                        [row("organization", domain="other")], [row()], [row("unknown")],
                        [row("organization"), row("domain", domain="finance")]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                source.validate(dict(schema=1, rules=entries), "organization")

    def test_pinned_blobs_ignore_worktree_index_replace_refs_and_environment(self):
        good = self.commit(json.dumps(dict(schema=1, rules=[row()])).encode())
        newer = self.commit(b'{"schema":1,"rules":[]}')
        self.git("replace", good, newer)
        self.target.write_text("bad")
        self.git("add", ".")
        with patch.dict(os.environ, {"GIT_DIR": "/wrong", "GIT_INDEX_FILE": "/wrong"}):
            self.assertEqual(source.read(self.path, good, "repository")["rules"][0]["rule"]["id"], "retry")
        source.check_base(self.path, good, newer)
        source.check_base(self.path, newer, newer)
        with self.assertRaises(ValueError):
            source.check_base(self.path, newer, good)
        (self.path / ".git/info/grafts").write_text(newer + " " + good + "\n")
        with self.assertRaises(ValueError):
            source.check_base(self.path, good, newer)

    def test_reject_absent_unpinned_noncommit_and_subdirectory_reads(self):
        rev = self.commit(b'{"schema":1,"rules":[]}')
        for oid in ("HEAD", rev[:9], rev.upper(), self.git("rev-parse", "HEAD^{tree}"), "0"*40):
            with self.subTest(oid=oid), self.assertRaises(ValueError):
                source.read(self.path, oid, "repository")
        with self.assertRaises(ValueError):
            source.read(self.target.parent, rev, "repository")
        with self.assertRaises(ValueError):
            source.read(Path("."), rev, "repository")

    def test_reject_duplicate_keys_unknown_encodings_and_large_objects(self):
        for blob in (b'{"schema":1,"rules":[],"rules":[]}', b'\xff',
                     b'{"schema":1,"rules":[]}' + b' '*rules.MAX_BYTES):
            with self.assertRaises(ValueError):
                source.read(self.path, self.commit(blob), "repository")

    def test_ignores_link_targets_executables_and_gitlinks(self):
        self.target.symlink_to("another-file")
        linked = self.commit()
        self.target.unlink()
        self.target.write_text('{"schema":1,"rules":[]}')
        self.target.chmod(0o755)
        executable = self.commit()
        self.git("update-index", "--add", "--cacheinfo", "160000", linked, source.location("repository"))
        self.git("commit", "-qm", "Gitlink")
        for oid in (linked, executable, self.git("rev-parse", "HEAD")):
            with self.subTest(oid=oid), self.assertRaises(ValueError):
                source.read(self.path, oid, "repository")

    def test_current_pr_cannot_supply_its_own_rules_even_for_a_linked_consumer(self):
        import guidance
        import knowledge
        import profile_store
        import roster
        repo = "fixture/app"
        source_repo = "fixture/central"
        published = row("organization")
        handbook = self.path / source.location("organization")
        handbook.parent.mkdir()
        handbook.write_text(json.dumps(dict(schema=1, rules=[published])))
        older = self.commit()
        published["rule"]["question"] = "Is the new version visible?"
        handbook.write_text(json.dumps(dict(schema=1, rules=[published])))
        newer = self.commit()
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, GIT_GAUNTLET_HOME=home):
            with profile_store.edit("demo", create=True) as profile:
                profile.update(profile_store.new("tester", [], [], 5))
                profile["repos"] = {repo: dict(path=home), source_repo: dict(path=str(self.path))}
            pins = [dict(repo=repo, base=older, paths=["orders/add.py"]),
                    dict(repo=source_repo, base=older, paths=["review-knowledge/manifest.json"])]
            for commit in (newer, older):
                args = ("demo", repo, "shared", source_repo, str(self.path), commit, "organization")
                knowledge.connect(*args, fingerprint=knowledge.connect(*args)["fingerprint"], confirmed=True)
                plan = roster.plan([], [], [])
                if commit == newer:
                    with self.assertRaises(ValueError):
                        guidance.prepare("demo", pins, [], plan)
                    continue
                guidance.prepare("demo", pins, [], plan)
                run = dict(profile="demo", pins=pins, plan=plan)
                self.assertEqual(plan["knowledge_sources"][0]["commit"], older)
                self.assertEqual(guidance.questions(run, "guardian"), ["[fixture/app] Can a retry repeat the charge?"])

    def test_repository_preference_is_scoped_and_overflow_is_visible(self):
        import guidance
        import knowledge
        import profile_store
        import roster
        items = [row(ident=f"retry-{i}") for i in range(9)]
        rev = self.commit(json.dumps(dict(schema=1, rules=items)).encode())
        repo = "fixture/app"
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, GIT_GAUNTLET_HOME=home):
            for who in ("one", "two"):
                with profile_store.edit(who, create=True) as profile:
                    profile.update(profile_store.new("tester", [], [], 5))
                    profile["repos"] = {repo: dict(path=str(self.path))}
            args = ("one", repo, "local", repo, str(self.path), rev, "repository")
            token = knowledge.connect(*args)["fingerprint"]
            with self.assertRaises(ValueError):
                knowledge.connect("two", *args[1:], fingerprint=token, confirmed=True)
            knowledge.connect(*args, fingerprint=token, confirmed=True)
            for who in ("one", "two"):
                plan = roster.plan([], [], [])
                guidance.prepare(who, [dict(repo=repo, base=rev, paths=["orders/new"])], [], plan)
                self.assertEqual(len(plan.get("guidance", [])), 8 if who == "one" else 0)
                self.assertEqual(len(plan.get("deferred_guidance", [])), 1 if who == "one" else 0)

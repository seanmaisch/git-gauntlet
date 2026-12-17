from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))
import follow_up as follow
import review


class Revisit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, {"GIT_GAUNTLET_HOME": str(self.root / "store"),
                                     "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.repo = self.root / "fixture"
        self.repo.mkdir()
        for target, answer in [(review, "validate_pins"), (follow.profile_store, "load"),
                               (follow.profile_store, "require_scope"), (follow.profile_store, "approved")]:
            fake = patch.object(target, answer, return_value={"path": str(self.repo)})
            fake.start()
            self.addCleanup(fake.stop)
        self.git("init", "-q")
        self.base = self.commit("base")
        self.head = self.commit("first")
        self.fresh = self.commit("next\nsecond line")
        pin = dict(url="https://github.com/sample/a/pull/1", repo="sample/a", head=self.head,
                   number=1, paths=["changed file"], viewer="reader", base=self.base,
                   merge_base=self.base, base_ref="main",
                   head_repo="sample/a", head_ref="topic", requirements_sha256="a"*64)
        rev = review.digest([pin])
        finding = dict(id="F1", repo=pin["repo"], number=1, tree="head", path="changed file",
                       start=1, end=1, sha256=follow.evidence._hash("first"), inline=True)
        self.old = dict(id="a"*20, schema=2, profile="one", pins=[pin], revision=rev,
                        phase="verified", evidence=dict(revision=rev, findings=[finding]),
                        drafts={"secret": "old grant"})
        self.new = dict(id="b"*20, schema=2, profile="one", pins=[dict(pin, head=self.fresh)],
                        phase="independent", jobs={}, drafts={})
        self.new["revision"] = review.digest(self.new["pins"])
        self.citation = dict(repo=pin["repo"], number=1, tree="head", path="changed file",
                             start=1, end=1, quote="next")
        review.save(review.filename(self.old["id"]), self.old)
        follow.remember(self.old)

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=test", "-c",
            "user.email=test@example.invalid", *args], cwd=self.repo, text=True).strip()

    def commit(self, value):
        (self.repo / "changed file").write_text(value)
        self.git("add", "changed file")
        self.git("commit", "-qm", value)
        return self.git("rev-parse", "HEAD")

    def test_private_selection_and_complete_reconciliation(self):
        self.assertEqual(follow.latest(self.new), self.old["id"])
        delta = follow.attach(self.new, self.old["id"])
        self.assertEqual(delta["sample/a"]["paths"], ["changed file"])
        self.assertNotIn("F1", repr(delta))
        self.assertFalse(self.new["drafts"])
        with self.assertRaises(ValueError):
            follow.prior_findings(self.new)
        self.new["phase"] = "checking"
        for invalid in (None, {}, {"F1":{"status":"resolved","evidence":""}}):
            self.new["resolutions"] = invalid
            with self.assertRaises(ValueError):
                follow.require_reconciled(self.new)
        follow.resolve(self.new, {"F1": dict(status="partial", evidence="Boundary still fails")})
        follow.require_reconciled(self.new)
        self.new["resolutions"]["F1"]["status"] = "resolved"
        with self.assertRaises(ValueError):
            follow.require_reconciled(self.new)

    def test_continuing_issues_require_current_evidence(self):
        follow.attach(self.new, self.old["id"])
        self.new.update(phase="checking", obligations={"x": {"status": "verified", "repo": "sample/a"}})
        decision = {"status":"outstanding","evidence":"observed again"}
        self.new["resolutions"] = {"F1": decision}
        empty = {"findings":[]}
        with self.assertRaises(ValueError):
            follow.check_continuity(self.new, empty)
        follow.check_continuity(self.new, self.old["evidence"])
        decision["status"] = "resolved"
        with self.assertRaises(ValueError):
            follow.check_continuity(self.new, self.old["evidence"])
        decision["status"] = "unverified"
        with self.assertRaises(ValueError):
            follow.check_continuity(self.new, empty)
        self.new["obligations"]["x"]["status"] = "partial"
        follow.check_continuity(self.new, empty)

    def test_closure_requires_reported_skeptic_and_current_source(self):
        follow.attach(self.new, self.old["id"])
        self.new["phase"] = "checking"
        decision = dict(status="resolved", evidence="The new fallback preserves zero", verifier="resolved",
                        citation=self.citation)
        for state in ("waiting", "waived"):
            self.new["jobs"] = {"skeptic": {"state": state}}
            with self.assertRaises(ValueError):
                follow.resolve(self.new, {"F1": decision})
        self.new["jobs"]["skeptic"]["state"] = "reported"
        for delta in (dict(number=2), dict(tree="merge_base"), dict(repo="other/repo"),
                      dict(quote="first"), dict(path="Missing.py"), dict(start=777, end=777)):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                follow.resolve(self.new, {"F1": dict(decision, citation=dict(self.citation, **delta))})
        for change in (dict(verifier=None), dict(citation=None), dict(verifier="partial"),
                       dict(verifier="outstanding", counter=self.citation)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                follow.resolve(self.new, {"F1": dict(decision, **change)})
        follow.resolve(self.new, dict(F1=dict(decision, verifier="outstanding",
            counter=dict(self.citation, start=2, end=2, quote="second line"))))
        follow.require_reconciled(self.new)
        self.assertNotIn("second line", repr(self.new))
        self.assertNotIn("quote", repr(self.new["resolutions"]))

    def test_old_trigger_alone_cannot_close(self):
        self.new["pins"][0]["head"] = self.head
        self.new["revision"] = review.digest(self.new["pins"])
        follow.attach(self.new, self.old["id"])
        self.new.update(phase="checking", jobs={"skeptic": {"state": "reported"}})
        with self.assertRaisesRegex(ValueError, "unchanged"):
            follow.resolve(self.new, dict(F1=dict(status="superseded", evidence="A guard exists",
                verifier="superseded", citation=dict(self.citation, quote="first"))))

    def test_unverified_twice_then_resolved(self):
        run = self.new
        for ident, text in [("c", "third"), ("d", "fixed"), ("e", "after")]:
            follow.attach(run, follow.latest(run))
            run.update(phase="checking", jobs={"skeptic": {"state": "reported"}},
                       obligations={"x": {"status": "partial", "repo": "sample/a"}})
            prior, = follow.prior_findings(run)
            self.assertEqual(prior["origin"]["commit"], self.head)
            self.assertEqual(prior["origin"]["revision"], self.old["revision"])
            self.assertEqual(prior["id"], "F1")
            if ident != "c":
                self.assertEqual(prior["status"], "unverified")
                self.assertFalse(prior["inline"])
            if ident == "e":
                decision = dict(status="resolved", evidence="Deadline checked inclusively",
                                verifier="resolved", citation=dict(self.citation, quote="fixed"))
            else:
                decision = dict(status="unverified", evidence="Test unavailable")
            follow.resolve(run, dict(F1=decision))
            follow.require_reconciled(run)
            summary = dict(revision=run["revision"], findings=[])
            follow.check_continuity(run, summary)
            self.assertFalse(summary["findings"])
            run.update(phase="verified", evidence=summary)
            review.save(review.filename(run["id"]), run)
            follow.remember(run)
            review.filename(run["previous"]).unlink()
            pins = [dict(run["pins"][0], head=self.commit(text))]
            run = dict(id=ident*20, schema=2, profile="one", pins=pins, revision=review.digest(pins),
                       phase="independent", jobs={})
        follow.attach(run, follow.latest(run))
        run["phase"] = "analysis"
        self.assertEqual(follow.prior_findings(run), [])

    def test_same_slug_after_reset_has_no_prior(self):
        self.new["profile_instance"] = "b" * 64
        for previous in (self.old, dict(self.old, profile_instance="c" * 64)):
            review.save(review.filename(previous["id"]), previous)
            follow.remember(previous)
            self.assertIsNone(follow.latest(self.new))
            with self.assertRaises(ValueError):
                follow.attach(self.new, previous["id"])

    def test_do_not_inherit_across_scopes_or_rewrites(self):
        for patch_pin in (dict(head=self.base), dict(base_ref="other"), dict(viewer="other"),
                          dict(requirements_sha256="b"*64), dict(head_repo="other/fork")):
            other = deepcopy(self.new)
            other["pins"][0].update(patch_pin)
            with self.assertRaises(ValueError):
                follow.compare(other, self.old)
        for other in (dict(self.new, profile="two"),
                      dict(self.new, pins=self.new["pins"]+[dict(self.new["pins"][0], url="other")])):
            self.assertIsNone(follow.latest(other))
            with self.assertRaises(ValueError):
                follow.compare(other, self.old)
        review.filename(self.old["id"]).unlink()
        self.assertIsNone(follow.latest(self.new))

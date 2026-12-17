"""Local proposal generation using stubbed immutable source reads."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))

import guidance
import knowledge_source
import proposal


class Proposal(unittest.TestCase):
    def setUp(self):
        self.repo = "fixture/origin"
        self.rule = dict(id="retry", version=2, status="active", title="Repeated requests",
                         question="What happens if a reply is lost?",
                         exception="The provider may already prevent duplicates.",
                         reviewers=["integrator"], match={"signals": ["external"]})
        self.current = dict(schema=1, rules=[dict(scope="domain", domain="unrelated",
                            rule=dict(self.rule, id="second-rule", title="Unrelated guidance"))])
        self.source = dict(origin="fixture/knowledge", path="/fixture", commit="a"*40,
                           level="domain", domain="ordering")
        self.lesson = dict(rule=self.rule, replay="passed", summary="Private incident",
                           evidence="Sensitive evidence", run="private-run")
        self.profile = dict(identities=["personal-identity"], repos={self.repo: dict(
            sources={"team": self.source}, learning={"retry": self.lesson})})

    def prepare(self):
        self.source.setdefault("digest", guidance.digest(self.current))
        with patch.object(knowledge_source, "read", return_value=self.current):
            return proposal.prepare(self.profile, self.repo, "team", "retry")

    def test_domain_change_is_selective_and_has_no_side_effects(self):
        self.source["digest"] = guidance.digest(self.current)
        before = deepcopy((self.profile, self.current))
        result = self.prepare()
        self.assertEqual((self.profile, self.current), before)
        self.assertEqual(result["manifest"]["rules"], self.current["rules"] + [
            dict(scope="domain", domain="ordering", rule=self.rule)])
        self.assertEqual(result["filename"], "review-knowledge/manifest.json")
        self.assertEqual(result["commit"], self.source["commit"])
        for term in ("Private incident", "Sensitive evidence", "private-run", "personal-identity",
                     "/fixture", self.repo):
            self.assertNotIn(term, json.dumps(result))
        for key in ("title", "body", "diff"):
            self.assertNotIn("unrelated", result[key].lower())
        self.assertIn(self.rule["question"], result["diff"])
        self.assertIn(self.rule["exception"], result["body"])

    def test_new_version_replaces_only_matching_row(self):
        self.source.update(level="repository", domain=None, origin=self.repo)
        old = dict(self.rule, version=1, title="Earlier title")
        self.current.update(rules=[dict(scope="repository", rule=old)])
        result = self.prepare()
        self.assertEqual(result["manifest"]["rules"], [dict(scope="repository", rule=self.rule)])
        self.assertIn("Earlier title", result["diff"])
        self.assertNotIn("Earlier title", result["body"])
        self.assertEqual(result["filename"], ".git-gauntlet/manifest.json")

    def test_conflicts_downgrades_and_noop_refused(self):
        for old in (self.rule, dict(self.rule, title="Collision"), dict(self.rule, version=3)):
            self.current.update(rules=[dict(scope="domain", domain="ordering", rule=old)])
            self.source["digest"] = guidance.digest(self.current)
            with self.assertRaises(ValueError):
                self.prepare()
        self.source["domain"] = "other"
        with self.assertRaisesRegex(ValueError, "scope"):
            self.prepare()

    def test_approval_replay_and_drift_guards(self):
        self.lesson["replay"] = "failed"
        with self.assertRaises(ValueError):
            self.prepare()
        self.lesson["replay"] = "passed"
        self.rule["status"] = "proposed"
        with self.assertRaises(ValueError):
            self.prepare()
        self.rule["status"] = "active"
        self.source["digest"] = "b"*64
        with self.assertRaisesRegex(ValueError, "changed"):
            self.prepare()
        with self.assertRaises(ValueError):
            proposal.prepare(self.profile, "other/repo", "team", "retry")

    def test_no_implicit_domain_or_cross_scope_supersedure(self):
        self.rule["replaces"] = "second-rule"
        with self.assertRaisesRegex(ValueError, "scope"):
            self.prepare()
        self.source["domain"] = None
        with self.assertRaisesRegex(ValueError, "domain"):
            self.prepare()
        self.source.update(level="repository")
        with self.assertRaisesRegex(ValueError, "repository"):
            self.prepare()

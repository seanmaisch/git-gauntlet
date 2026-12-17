"""Exercise maintenance triage without reading real connections or run history."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))

import audit
import guidance
import incident
import knowledge_source
import profile_store as store


class Audit(TestCase):
    def setUp(self):
        self.repo = "fixture/shop"
        self.rule = dict(id="retry", title="Duplicate requests", version=1, status="active",
                         reviewers=["guardian", "detective"], match={"signals": ["billing"]},
                         question="What happens after a lost reply?", exception="A unique key can protect retries.")
        self.lesson = dict(rule=self.rule, kind="miss", cause="coverage", summary="Private detail",
                           approved="2024-01-01T00:00:00+00:00", rev="a"*40)
        self.entry = dict(learning={"retry": self.lesson}, scan=dict(rev="b"*40, languages={"Python": {}}))
        self.profile = {"repos": {self.repo: self.entry}}
        for obj, name, val in [(store, "load", self.profile), (store, "now", "2025-01-01T00:00:00+00:00")]:
            ctx = patch.object(obj, name, return_value=val)
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_only_selected_domain_flagged_without_raw_incident_or_prose(self):
        other = dict(self.rule, version=2)
        hidden = dict(self.rule, id="unselected")
        doc = dict(schema=1, rules=[dict(scope="domain", domain="orders", rule=other),
                                    dict(scope="organization", rule=hidden)])
        self.entry["sources"] = {"team": dict(level="domain", domain="orders", commit="c"*40,
                                             path="/fixture", approved=store.now(), digest=guidance.digest(doc))}
        before = deepcopy(self.profile)
        with patch.object(knowledge_source, "read", return_value=doc):
            result = audit.report("one", self.repo)
        self.assertEqual(self.profile, before)
        self.assertEqual({g["issue"] for g in result["groups"]},
                         {"divergent-id", "duplicate-question", "possible-overlap"})
        self.assertEqual(result["private_misses_by_cause"], {"coverage": 1})
        self.assertEqual(result["rules"][0]["flags"], ["recheck-approval-age", "recheck-revision"])
        self.assertEqual(result["rules"][1]["flags"], [])
        for hidden in ("Private detail", "unselected", "lost reply", "/fixture"):
            self.assertNotIn(hidden, json.dumps(result))

    def test_lifecycle_advice_does_not_deactivate(self):
        for ident, replaces in (("updated", "retry"), ("orphan", "missing")):
            self.entry["learning"][ident] = dict(self.lesson, kind="success",
                rule=dict(self.rule, id=ident, replaces=replaces, match={"technologies": ["Rust"]}))
        self.entry["learning"]["old"] = dict(self.lesson, rule=dict(self.rule, id="old", status="retired"))
        result = audit.report("one", self.repo, days=400)
        rows = {row["id"]: row for row in result["rules"]}
        self.assertIn("active-predecessor", rows["retry"]["flags"])
        self.assertIn("technology-unconfirmed", rows["updated"]["flags"])
        self.assertIn("missing-predecessor", rows["orphan"]["flags"])
        self.assertEqual(rows["old"]["status"], "retired")
        self.assertEqual(result["private_misses_by_cause"], {"coverage": 1})
        self.assertEqual(self.rule["status"], "active")

    def test_one_count_per_role_even_with_retries_and_repeated_run_arguments(self):
        ref = dict(source="personal", id="retry", digest=guidance.digest(self.rule), repo=self.repo)
        plan = dict(guidance=[dict(ref, roles=["detective", "guardian"]),
                              dict(ref, roles=["detective"], digest="previous"),
                              dict(ref, roles=["guardian"], repo="other/project")],
                    deferred_guidance=[dict(ref, role="integrator"), dict(ref, role="another", digest=None)])
        jobs = dict(detective=dict(state="reported", attempts=[dict(handle="x"), dict(handle="y")],
                                   assignment="current"),
                    guardian=dict(state="waived", attempts=[dict(handle=None)]))
        tasks = dict(a=dict(repo=self.repo, role="detective", status="verified"),
                     b=dict(repo="linked", role="guardian", status="missing"))
        run = dict(plan=plan, jobs=jobs, obligations=tasks)
        with patch.object(incident, "verified_run", return_value=run) as verified:
            result = audit.report("one", self.repo, ["run", "run"])
            verified.assert_called_once_with("one", self.repo, "run")
            self.assertEqual(result["roles"]["guardian"]["waived"], 1)
            self.assertEqual(result["rules"][0]["usage"],
                             dict(planned=2, dispatched=1, reported=1, covered=1, deferred=1))
            self.assertEqual((result["unattributed_deferred"], result["unmatched_assignments"]), (1, 1))
            tasks["a"]["status"] = "partial"
            counts = audit.report("one", self.repo, ["run"])["rules"][0]["usage"]
            self.assertEqual((counts["covered"], counts["reported"]), (0, 1))

    def test_scope_and_history_require_verified_bindings(self):
        with self.assertRaises(ValueError):
            audit.report("one", "other/app")
        for invalid in (False, 0, -1):
            with self.assertRaises(ValueError):
                audit.report("one", self.repo, days=invalid)
        with patch.object(incident, "verified_run", side_effect=ValueError("wrong account")):
            with self.assertRaisesRegex(ValueError, "wrong account"):
                audit.report("one", self.repo, ["bad"])

    def test_unseen_does_not_imply_bad_advice(self):
        with patch.object(incident, "verified_run", return_value=dict(plan={}, jobs={}, obligations={})):
            result = audit.report("one", self.repo, ["older"])
            self.assertIn("no-dispatch-in-sample", result["rules"][0]["flags"])
            self.assertEqual(result["rules"][0]["status"], "active")

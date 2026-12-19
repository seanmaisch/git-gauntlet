"""Check the Chief's per-PR decisions using the isolated workflow harness."""

from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

import test_workflow as workflow
from action import claim, preview, recommend, settle
import review


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.case = workflow.WorkflowTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()

    def verified(self, *, missing=False, platform="codex"):
        run = self.case.start_run(platform)
        if missing:
            review.event(run, "fail", "guardian", "timeout")
            review.event(run, "fail", "guardian", "unavailable")
            review.event(run, "waive", "guardian", confirmed=True)
        return self.case.complete(run)

    def request(self, index=1, **changes):
        pin = self.case.pins[index]
        assessment = dict(merge="merge", validation="sufficient", eligibility="eligible",
                          findings={}, conditions=[], rationale="Both key formats reach the same handler.")
        assessment.update(changes)
        return dict(target=pin["url"], head=pin["head"], assessment=assessment)

    @staticmethod
    def finding(run, ident="F1", index=1):
        # Stub the already checked coordinate. Installed tests verify real Git anchors.
        pin = run["pins"][index]
        run["evidence"]["findings"].append(dict(
            id=ident, repo=pin["repo"], number=pin["number"], tree="head",
            path=pin["paths"][0], start=12, end=12, changed=True, inline=True,
            inline_eligible=True, raised_by=["detective"], sha256=review.digest(ident), support=[]))

    def blocker(self, index=1):
        return self.request(index, merge="hold", findings={"F1": "merge-blocker"},
                            rationale="Existing clients lose their saved values on merge.",
                            conditions=["Accept the old key.", "Verify an old client can read its data."])

    def test_clean_nonblocking_and_contained_rollout_can_all_approve(self):
        for platform in ("codex", "claude"):
            run = self.verified(platform=platform)
            self.assertEqual(recommend(run, self.request())["event"], "APPROVE")
            self.finding(run)
            polish = self.request(findings={"F1": "nonblocking"},
                                  rationale="Both keys work. Improving the label can wait.")
            self.assertEqual(recommend(run, polish)["event"], "APPROVE")
            gated = self.request(findings={"F1": "contained"},
                                 rationale="The disabled export has no active worker. Test before enabling.")
            self.assertEqual(recommend(run, gated)["event"], "APPROVE")
            self.assertFalse(run["drafts"])
            self.assertFalse(self.case.rows)

    def test_verified_blocker_stands_despite_unrelated_coverage_and_check_gaps(self):
        for missing in (False, True):
            run = self.verified(missing=missing)
            if missing:
                self.assertEqual(recommend(run, self.request())["event"], "COMMENT")
                run["evidence"]["checks"] = [dict(result="failed")]
            self.finding(run)
            self.assertEqual(recommend(run, self.blocker())["event"], "REQUEST_CHANGES")

    def test_an_approval_can_include_a_verified_optional_inline_suggestion(self):
        run = self.verified()
        self.finding(run)
        plan = self.case.feedback(run)
        plan.pop("event")
        plan.update(self.request(findings={"F1": "nonblocking"}))
        plan.update(summary="Both inputs work. The naming suggestion is optional.",
                    comments=[dict(finding="F1", path="src/handler.py", side="RIGHT", line=12,
                                   body="Optional — use the same label as the caller.")])
        draft = preview(run, plan)
        self.assertEqual(draft["preview"]["payload"]["event"], "APPROVE")
        self.assertTrue(draft["preview"]["payload"]["body"].startswith("@Writer-9\n\n"))
        comment, = draft["preview"]["payload"]["comments"]
        self.assertEqual(comment["body"], plan["comments"][0]["body"] + "\n\n*Raised by The Detective.*")
        self.assertEqual(set(comment), {"path", "side", "line", "body"})
        self.assertNotIn("assessment", draft["preview"]["payload"])
        self.assertNotIn("rationale", draft["preview"]["payload"])
        self.assertFalse(self.case.rows)

    def test_hold_needs_a_verified_correction_owned_by_this_diff(self):
        run = self.verified()
        waiting = self.request(merge="hold", conditions=["Confirm the rollout order."],
                               rationale="A dependent change has not shipped yet.")
        self.assertEqual(recommend(run, waiting)["event"], "COMMENT")
        self.finding(run)
        item = run["evidence"]["findings"][0]
        item["changed"] = False
        other = run["pins"][0]
        item["support"] = [dict(changed=True, repo=other["repo"], number=other["number"])]
        with self.assertRaises(ValueError):
            recommend(run, self.blocker())
        item["support"].append(dict(changed=True, repo=item["repo"], number=item["number"]))
        self.assertEqual(recommend(run, self.blocker())["event"], "REQUEST_CHANGES")

    def test_unresolved_scope_or_insufficient_validation_is_a_comment(self):
        run = self.verified()
        for merge in ("conditional", "insufficient"):
            request = self.request(merge=merge, validation="insufficient",
                                   rationale="Supported client versions are unclear.",
                                   conditions=["Confirm the minimum supported version."])
            self.assertEqual(recommend(run, request)["event"], "COMMENT")
        self.finding(run)
        scope = self.request(merge="conditional", findings={"F1": "unresolved"},
                             rationale="The retention policy could include archived keys.",
                             conditions=["Confirm how archived keys should be handled."])
        self.assertEqual(recommend(run, scope)["event"], "COMMENT")

    def test_nonindependent_viewer_cannot_cast_a_formal_vote(self):
        for role in ("author", "contributor", "unknown"):
            self.case.pins[1]["relationship"] = role
            run = self.verified()
            decision = recommend(run, self.request())
            self.assertEqual(decision["event"], "COMMENT")
            self.assertEqual(decision["allowed_events"], [] if role == "unknown" else ["COMMENT"])
            self.finding(run)
            self.assertEqual(recommend(run, self.blocker())["event"], "COMMENT")

    def test_formal_eligibility_is_separate_from_independence(self):
        run = self.verified()
        for value in ("comment-only", "unknown", "ineligible"):
            self.assertEqual(recommend(run, self.request(eligibility=value))["event"], "COMMENT")

    def test_unaccepted_check_gaps_preclude_approval(self):
        run = self.verified()
        for result in ("failed", "unverified"):
            run["evidence"]["checks"] = [dict(result=result)]
            self.assertEqual(recommend(run, self.request())["event"], "COMMENT")
            review.accept_checks(run, True)
            self.assertEqual(recommend(run, self.request())["event"], "APPROVE")
            self.assertFalse(run["drafts"])
            self.assertFalse(self.case.rows)

    def test_linked_targets_cannot_borrow_findings_or_decisions(self):
        self.case.pins[0]["relationship"] = "independent"
        self.case.pins[0]["attribution"]["coauthored"] = []
        run = self.verified()
        self.finding(run, index=0)
        self.finding(run, ident="F2", index=1)
        self.assertEqual(recommend(run, self.blocker(0))["event"], "REQUEST_CHANGES")
        safe = self.request(1, findings={"F2": "nonblocking"})
        self.assertEqual(recommend(run, safe)["event"], "APPROVE")
        for bad in (self.blocker(1), self.request(0), self.request(1, findings={"F3": "nonblocking"}),
                    dict(safe, head=self.case.pins[0]["head"])):
            with self.assertRaises(ValueError):
                recommend(run, bad)

    def test_reject_contradictory_or_incomplete_judgments(self):
        run = self.verified()
        self.finding(run)
        for changes in (dict(merge="merge"), dict(merge="merge", findings={"F1": "unresolved"}),
                        dict(findings={"F1": "P1"}), dict(rationale=" ")):
            request = self.blocker()
            request["assessment"].update(changes)
            with self.assertRaises(ValueError):
                recommend(run, request)

    def test_changed_assessment_or_event_requires_fresh_permission(self):
        run = self.verified()
        plan = self.case.feedback(run)
        plan.pop("event", None)
        plan.update(self.request())
        first = preview(run, plan)
        self.assertEqual(first["preview"]["payload"]["event"], "APPROVE")
        self.assertIn("APPROVE", first["choices"][0])
        self.assertIn("COMMENT", first["choices"][1])
        revised = deepcopy(plan)
        revised["assessment"]["rationale"] = "Verified the caller and the compatibility adapter."
        neutral = dict(plan, event="COMMENT")
        for changed in (revised, neutral):
            with self.assertRaises(ValueError):
                self.case.claim(run, changed, first["fingerprint"])
        second = preview(run, neutral)
        self.assertEqual(second["preview"]["payload"]["event"], "COMMENT")
        self.assertEqual(second["recommendation"]["event"], "APPROVE")
        self.assertNotIn("Recommended", second["choices"][0])
        with self.assertRaises(ValueError):
            self.case.claim(run, plan, first["fingerprint"])
        self.assertFalse(self.case.rows)

    def test_private_only_preview_revokes_earlier_permission(self):
        run = self.verified()
        plan = self.case.feedback(run)
        old = preview(run, plan)
        for value in ("ineligible", "unknown"):
            revised = dict(plan, **self.request(eligibility=value))
            private = preview(run, revised)
            self.assertIsNone(private["fingerprint"])
            self.assertFalse(any("Submit" in choice for choice in private["choices"]))
            read = Mock()
            for draft in (plan, revised):
                with self.assertRaises(ValueError):
                    claim(run, draft, old["fingerprint"], self.case.rows, read_current=read)
            read.assert_not_called()
        self.assertFalse(self.case.rows)

    def test_no_formal_override_without_supporting_evidence(self):
        run = self.verified()
        plan = self.case.feedback(run)
        with self.assertRaises(ValueError):
            preview(run, dict(plan, event="REQUEST_CHANGES"))
        self.finding(run)
        plan.update(self.blocker())
        with self.assertRaises(ValueError):
            preview(run, dict(plan, event="APPROVE"))
        plan.pop("event")
        draft = preview(run, plan)
        self.assertEqual(draft["preview"]["payload"]["event"], "REQUEST_CHANGES")
        neutral = dict(plan, event="COMMENT")
        with self.assertRaises(ValueError):
            self.case.claim(run, neutral, draft["fingerprint"])
        replacement = preview(run, neutral)
        ref = self.case.claim(run, neutral, replacement["fingerprint"])["reservation"]
        self.assertEqual(settle(run, neutral, self.case.rows, ref, "confirmed"), replacement["preview"])

    def test_settle_exact_original_event_after_check_acceptance(self):
        run = self.verified()
        run["evidence"]["checks"] = [dict(result="failed")]
        plan = self.case.feedback(run)
        plan.pop("event")
        proposed = preview(run, plan)
        self.assertEqual(proposed["preview"]["payload"]["event"], "COMMENT")
        ref = self.case.claim(run, plan, proposed["fingerprint"])["reservation"]
        review.accept_checks(run, True)
        self.assertEqual(recommend(run, self.request())["event"], "APPROVE")
        with self.assertRaises(ValueError):
            settle(run, dict(plan, event="APPROVE"), self.case.rows, ref, "confirmed")
        self.assertEqual(settle(run, plan, self.case.rows, ref, "confirmed"), proposed["preview"])

    def test_prior_compact_plan_is_settlement_only(self):
        run = self.verified()
        plan = self.case.feedback(run)
        original = preview(run, plan)["preview"]
        original["payload"]["body"] = original["payload"]["body"].removeprefix("@Writer-9\n\n")
        del plan["assessment"]
        with self.assertRaises(ValueError):
            preview(run, plan)
        ref = review.digest(original)
        self.case.rows[ref] = dict(status="reserved", run=run["id"], action_hash=ref)
        self.assertEqual(settle(run, plan, self.case.rows, ref, "confirmed"), original)

    def test_search_evidence_changes_the_decision_without_a_fixture_verdict(self):
        case = json.loads(Path(__file__).with_name("search_review.json").read_text())
        # Freeze the Chief's evidence classifications separately from the blind
        # input. No event, PR identity or action-specific rule goes in the case.
        assessments = {
            "A": dict(merge="conditional", validation="insufficient",
                      findings=dict.fromkeys(case["observations"], "unresolved"),
                      conditions=["Confirm both scope changes and pagination.",
                                  "Check the preview's handling of failed searches."]),
            "B": dict(merge="hold", findings=dict(F1="nonblocking", F2="nonblocking", F3="merge-blocker"),
                      conditions=["Remove the raw query from error tags.", "Verify the redaction."]),
            "C": dict(merge="merge", findings=dict(F1="nonblocking", F2="nonblocking", F3="contained")),
        }
        results = set()
        for scenario in case["scenarios"]:
            run = self.verified()
            for key in case["observations"]:
                self.finding(run, key)
            request = self.request(**assessments[scenario["id"]], rationale=scenario["evidence"])
            decision = recommend(run, request)
            plan = self.case.feedback(run)
            plan.pop("event")
            plan.update(request, summary=scenario["evidence"])
            draft = preview(run, plan)
            self.assertEqual(draft["preview"]["payload"]["event"], decision["event"])
            results.add(decision["event"])
        self.assertEqual(len(results), 3)
        self.assertFalse(self.case.rows)

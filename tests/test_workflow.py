"""Exercise the local workflow with synthetic host events and immutable PR fixtures.

Nothing here launches reviewers or speaks to GitHub. Host-level evidence is evaluated
separately. A fixture event means the harness reported that event to the ledger.
"""
import contextlib
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))

import action
import assignments
import evidence
from profile_store import AREAS, edit, new
import review


def pin(repo, head, number, relationship):
    return dict(provider="github", state="OPEN", repo=repo, number=number,
                url=f"https://github.com/{repo}/pull/{number}", viewer="tester", author=f"Writer-{number}",
                attribution={"pr_author_resolved": True, "commit_set_complete": True,
                             "unresolved_author_slots": 0, "authored": [],
                             "coauthored": [head] if relationship == "contributor" else []},
                head_repo=repo, head_ref=f"feature-{number}", base_ref="main",
                head=head, base="1"*40, merge_base="2"*40, relationship=relationship,
                requirements_sha256=review.digest(f"requirement {number}"),
                paths=["src/handler.py"], deleted=[], commit_count=1)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        environ = patch.dict(os.environ, {"GIT_GAUNTLET_HOME": str(self.home)})
        environ.start()
        self.addCleanup(environ.stop)
        self.pins = [pin("fixture/producer", "a"*40, 7, "contributor"),
                     pin("fixture/consumer", "b"*40, 9, "independent")]
        with edit("sample", create=True) as profile:
            profile.update(new("tester", [], [], 5))
            for p in self.pins:
                profile["repos"][p["repo"]] = dict(
                    scan={"rev": p["head"]}, areas=dict.fromkeys(AREAS),
                    path=str(self.home), lessons={}, relationship="fixture")
        self.rows = {}
        self.serial = 0

    def start_run(self, platform="codex", *, planned=True, **kwargs):
        s = review.new("sample", deepcopy(self.pins), platform, **kwargs)
        if planned:
            review.event(s, "plan", value=self.assignments(s))
        return s

    def assignments(self, s):
        target = "linked" if len(s["pins"]) > 1 else s["pins"][0]["repo"]
        return [dict(id=role, role=role, repo=target, behavior="Old keys remain valid")
                for role in s["plan"]["reviewers"]]

    def cover(self, s):
        rows = [dict(id=k, status="verified", sources=["p1f1"], evidence="handler.py:12 accepts either key")
                for k, row in s["obligations"].items() if row["status"] == "pending"]
        if rows:
            review.event(s, "coverage", value=rows)

    def packet(self, s):
        return dict(revision=s["revision"], findings=[], checks=[])

    def receipt(self, s, role, **overrides):
        brief = assignments.brief(s, role)
        report = dict(role=role, assignment=brief["assignment"], revision=brief["revision"], status="complete",
                      obligations=list(brief["obligations"]), files=list(brief["files"]))
        return dict(report, **overrides)

    def finish_wave(self, s):
        while review.status(s)["next"]:
            wave = review.status(s)["next"]
            for role in wave:
                self.serial += 1
                review.event(s, "start", role, f"fixture-{self.serial}")
            for role in reversed(wave):
                review.event(s, "done", role, self.receipt(s, role))

    def complete(self, s):
        self.finish_wave(s)
        review.event(s, "announced")
        self.cover(s)
        review.event(s, "followup", value="material")
        self.finish_wave(s)
        review.verify(s, self.pins, self.packet(s))
        return s

    def feedback(self, s, index=1):
        p = self.pins[index]
        actors = {"chief", *s["jobs"]}
        participants = {r: dict(tool=s["platform"], model="not exposed",
                                reasoning="not exposed", implementation="unknown") for r in actors}
        assessment = dict(merge="merge", validation="sufficient", eligibility="eligible",
                          findings={}, conditions=[], rationale="Both client versions accept the new key.")
        return dict(kind="publish", target=p["url"], head=p["head"], event="COMMENT",
                    summary="Handle the legacy response before the producer rolls out.",
                    comments=[], assessment=assessment,
                    participants=participants)

    def correction(self, index=0):
        p = self.pins[index]
        return dict(kind="implement", target=p["url"], head=p["head"],
                    changes=["Preserve the old key during rollout"])

    def claim(self, s, plan, token, current=None):
        return action.claim(s, plan, token, self.rows,
                            read_current=lambda _: deepcopy(self.pins if current is None else current))

    def test_auto_fills_known_capacity_and_refills_without_waiting_for_wave(self):
        for platform in ("codex", "claude"):
            with self.subTest(platform=platform):
                s = self.start_run(platform, available=4, signals=["billing", "tests"])
                roles = list(s["jobs"])
                self.assertEqual(review.status(s)["next"], roles[:4])
                for role in roles[:4]:
                    review.event(s, "start", role, role)
                with self.assertRaises(ValueError):
                    review.event(s, "start", roles[4], roles[4])
                review.event(s, "done", roles[1], self.receipt(s, roles[1]))
                self.assertEqual(review.status(s)["next"], [roles[4]])
                review.event(s, "start", roles[4], roles[4])
                review.event(s, "limit", value="1")
                self.assertEqual(review.status(s)["concurrency"], dict(running=4, capacity=4, limit=1))
                review.event(s, "capacity", value="3")
                self.assertFalse(review.status(s)["next"])
                review.event(s, "limit", value="auto")
                self.assertEqual(review.status(s)["next"], roles[5:8])

    def test_unknown_slots_probe_until_refused_then_resume_at_observed_capacity(self):
        for platform in ("codex", "claude"):
            with self.subTest(platform=platform):
                s = self.start_run(platform, signals=["billing"])
                roles = list(s["jobs"])
                for role in roles[:3]:
                    self.assertEqual(review.status(s)["next"], [role])
                    review.event(s, "start", role, role)
                self.assertEqual(review.status(s)["next"], [roles[3]])
                review.event(s, "capacity", value="throttled")
                self.assertEqual(s["jobs"][roles[3]], {"state": "waiting", "attempts": []})
                self.assertFalse(review.status(s)["next"])
                path = review.filename(s["id"])
                review.save(path, s)
                s = review.read(path)
                self.assertEqual(review.status(s)["concurrency"], dict(limit="auto", capacity=3, running=3))
                review.event(s, "done", roles[2], self.receipt(s, roles[2]))
                self.assertEqual(review.status(s)["next"], [roles[3]])
                review.event(s, "start", roles[3], "resumed")
                self.assertFalse(review.status(s)["next"])
                review.event(s, "capacity", value="unknown")
                self.assertEqual(review.status(s)["next"], [roles[4]])
                with self.assertRaises(ValueError):
                    review.event(s, "announced")

    def test_zero_capacity_waits_without_consuming_retries_or_skipping_reviewers(self):
        s = self.start_run(available=0)
        self.assertEqual(s["limit"], 0)  # 2.1 can inspect but cannot dispatch an automatic run.
        role = next(iter(s["jobs"]))
        self.assertFalse(review.status(s)["next"])
        with self.assertRaises(ValueError):
            review.event(s, "start", role, "no-room")
        review.event(s, "capacity", value="throttled")
        self.assertFalse(review.status(s)["next"])
        self.assertEqual(s["jobs"][role]["attempts"], [])
        review.event(s, "capacity", value="1")
        self.assertEqual(review.status(s)["next"], [role])
        review.event(s, "fail", role, "denied")
        review.event(s, "fail", role, "unavailable")
        review.event(s, "capacity", value=10)
        self.assertFalse(review.status(s)["next"])
        review.event(s, "retry", role, confirmed=True)
        self.assertEqual(review.status(s)["next"], list(s["jobs"]))
        self.complete(s)

    def test_old_run_cap_and_invalid_capacity_changes(self):
        s = self.start_run(limit=2)
        del s["capacity"]  # A 2.1 ledger has only the saved numeric limit.
        self.assertEqual(review.status(s)["concurrency"], dict(limit=2, capacity=None, running=0))
        review.event(s, "capacity", value=10)
        self.assertEqual(len(review.status(s)["next"]), 2)
        before = deepcopy(s)
        for value in ("-1", "3.5", "auto", None, False):
            with self.assertRaises(ValueError):
                review.event(s, "capacity", value=value)
        for value in ("0", 101, "unknown"):
            with self.assertRaises(ValueError):
                review.event(s, "limit", value=value)
        self.assertEqual(s, before)

    def test_reloaded_waves_status_and_completion_barrier_on_both_platforms(self):
        for platform in ("codex", "claude"):
            with self.subTest(platform=platform):
                s = self.start_run(platform, limit=2, available=4, signals=["billing"])
                first, second = review.status(s)["next"]
                path = review.filename(s["id"])
                review.save(path, s)
                self.assertEqual(path.stat().st_mode & 0o077, 0)
                s = review.read(path)
                review.event(s, "start", first, "worker-one")
                with self.assertRaises(ValueError):
                    review.event(s, "start", second, "worker-one")
                review.event(s, "start", second, "worker-two")
                progress = review.status(s)
                self.assertFalse(progress["next"])
                self.assertEqual(set(progress), {"run", "revision", "phase", "mode", "jobs", "next", "missing", "concurrency"})
                self.assertEqual(set(progress["jobs"].values()), {"running", "waiting"})
                third = next(r for r, state in progress["jobs"].items() if state == "waiting")
                with self.assertRaises(ValueError):
                    review.event(s, "start", third, "worker-three")
                with self.assertRaises(ValueError):
                    review.event(s, "done", first, "mismatched revision")
                review.event(s, "done", second, self.receipt(s, second))
                self.assertEqual(review.status(s)["jobs"][second], "reported")
                with self.assertRaises(ValueError):
                    review.event(s, "announced")
                review.event(s, "limit", value=1)
                self.assertFalse(review.status(s)["next"])
                review.event(s, "done", first, self.receipt(s, first))
                self.finish_wave(s)
                self.assertEqual(s["phase"], "barrier")
                with self.assertRaises(ValueError):
                    review.event(s, "followup", value="material")
                review.event(s, "announced")
                self.cover(s)
                review.event(s, "followup", value="material")
                self.assertEqual(set(r for r, j in s["jobs"].items() if j["state"] == "waiting"),
                                 {"skeptic", "synthesizer"})
                with self.assertRaises(ValueError):
                    review.verify(s, self.pins, self.packet(s))
                self.finish_wave(s)
                review.verify(s, self.pins, self.packet(s))
                self.assertEqual(s["phase"], "verified")

    def test_only_current_complete_assignment_can_count(self):
        s = self.start_run()
        role = "advocate"
        old = self.receipt(s, role)
        with self.assertRaises(ValueError):
            review.event(s, "done", role, old)
        review.event(s, "start", role, "native")
        review.event(s, "fail", role, "partial")
        replacement = self.receipt(s, role)
        review.event(s, "start", role, "new-native")
        for bad in (s["revision"], old, self.receipt(self.start_run(), role),
                    dict(replacement, status="failed"), dict(replacement, role="guardian"),
                    dict(replacement, revision="f"*64), dict(replacement, obligations=[]),
                    dict(replacement, files=["src/handler.py"]), dict(replacement, findings=[])):
            with self.assertRaises(ValueError):
                review.event(s, "done", role, bad)
            self.assertEqual(s["jobs"][role]["state"], "running")
        review.event(s, "done", role, replacement)
        self.assertEqual(s["jobs"][role]["state"], "reported")

    def test_generated_assignments_own_work_and_hide_conclusions(self):
        import roster
        self.assertEqual(set(assignments.QUESTIONS), set(roster.CORE + roster.OPTIONAL))
        s = self.start_run(planned=False, technologies=["TypeScript"], comprehensive=True)
        plan = assignments.suggest(s)
        review.event(s, "plan", value=plan)
        self.assertEqual({r["repo"] for r in plan if r["role"] == "guardian"},
                         {p["repo"] for p in self.pins})
        s["resolutions"] = {"F1": "secret disposition"}
        s["drafts"] = {"old": "secret draft"}
        for role in s["jobs"]:
            brief = assignments.brief(s, role)
            self.assertEqual(set(brief["obligations"]), {o["id"] for o in plan if o["role"] == role})
            self.assertNotIn("secret", json.dumps(brief))
            self.assertEqual([p["head"] for p in brief["pins"]], [p["head"] for p in self.pins])
            if role.startswith("tech-"):
                self.assertEqual(brief["technology"], "TypeScript")
                self.assertIn("roles/technology.md", brief["references"])

    def test_undeclared_deleted_and_shared_paths_force_scout_then_explicit_gaps(self):
        self.pins[1].update(paths=["src/handler.py", "removed.py"], deleted=["removed.py"])
        s = self.start_run()
        self.assertEqual(assignments.inventory(s)["p2f2"],
                         dict(repo="fixture/consumer", tree="merge_base", path="removed.py"))
        while review.status(s)["next"]:
            role = review.status(s)["next"][0]
            review.event(s, "start", role, role)
            review.event(s, "done", role, self.receipt(s, role, files=["p1f1"]))
        review.event(s, "announced")
        for bad in ([], ["p2f1"], ["Missing.py:777"]):
            with self.assertRaises(ValueError):
                review.event(s, "coverage", value=[dict(id="guardian", status="verified",
                                                         evidence="Claim", sources=bad)])
        self.cover(s)
        self.assertEqual(assignments.unseen(s), ["p2f1", "p2f2"])
        review.event(s, "followup", value="routine")
        self.assertIn("scout", s["jobs"])
        for role in ("scout", "synthesizer"):
            review.event(s, "start", role, role)
            review.event(s, "done", role, self.receipt(s, role, files=["p2f1"]))
        self.assertEqual(assignments.unseen(s), ["p2f2"])
        with self.assertRaises(ValueError):
            review.verify(s, self.pins, self.packet(s))
        review.event(s, "incomplete", confirmed=True)
        review.verify(s, self.pins, self.packet(s))
        self.assertIn("unexamined-files", review.status(s)["missing"])
        with self.assertRaises(ValueError):
            action.preview(s, dict(self.feedback(s), event="APPROVE"))

    def test_empty_linked_diff_needs_no_borrowed_file_evidence(self):
        self.pins[0]["paths"] = []
        s = self.start_run(planned=False)
        review.event(s, "plan", value=assignments.suggest(s))
        self.finish_wave(s)
        review.event(s, "announced")
        empty = dict(id="r1-1", status="verified", sources=[], evidence="All edits reverted")
        with self.assertRaises(ValueError):
            review.event(s, "coverage", value=[dict(empty, sources=["p2f1"])])
        review.event(s, "coverage", value=[empty])

    def test_profile_reset_recreate_cannot_restore_old_authority(self):
        s = self.complete(self.start_run())
        plan = self.correction()
        token = action.preview(s, plan)["fingerprint"]
        with edit("sample") as p:
            repos = p["repos"]
            p.clear()
        with edit("sample", create=True) as p:
            p.update(new("tester", [], [], 5), repos=repos)
        with self.assertRaises(ValueError):
            self.claim(s, plan, token)
        with self.assertRaises(ValueError):
            action.preview(s, plan)
        self.assertFalse(self.rows)
        self.assertNotEqual(s["profile_instance"], self.start_run()["profile_instance"])

    def test_bad_checks_need_explicit_acceptance_per_verified_set_before_approval(self):
        s = self.complete(self.start_run())
        proposal = dict(self.feedback(s), event="APPROVE")
        s["evidence"]["checks"] = [dict(result="unverified", count=0)]
        with self.assertRaises(ValueError):
            review.accept_checks(s, False)
        with self.assertRaises(ValueError):
            action.preview(s, proposal)
        action.preview(s, self.feedback(s))
        review.accept_checks(s, True)
        self.assertFalse(self.rows)
        token = action.preview(s, proposal)["fingerprint"]
        s["evidence"]["checks"].append(dict(result="failed"))
        with self.assertRaises(ValueError):
            self.claim(s, proposal, token)

    def test_failure_recovery_requires_human_choice_and_fresh_handles(self):
        s = self.start_run(limit=1)
        role = review.status(s)["next"][0]
        review.event(s, "start", role, "failed")
        review.event(s, "fail", role, "contaminated")
        self.assertEqual(review.status(s)["jobs"][role], "waiting")
        with self.assertRaises(ValueError):
            review.event(s, "waive", role, confirmed=True)
        with self.assertRaises(ValueError):
            review.event(s, "start", role, "failed")
        review.event(s, "start", role, "replacement")
        review.event(s, "fail", role, "partial")
        self.assertEqual(review.status(s)["jobs"][role], "blocked")
        self.assertFalse(review.status(s)["next"])
        pending = next(r for r, j in s["jobs"].items() if j["state"] == "waiting")
        with self.assertRaises(ValueError):
            review.event(s, "start", pending, "waiting-for-decision")
        for op in ("retry", "waive"):
            with self.assertRaises(ValueError):
                review.event(s, op, role)
        stopped = deepcopy(s)
        review.event(stopped, "stop")
        self.assertFalse(review.status(stopped)["next"])
        with self.assertRaises(ValueError):
            review.event(stopped, "retry", role, confirmed=True)
        retried = deepcopy(s)
        review.event(retried, "retry", role, confirmed=True)
        self.complete(retried)
        self.assertFalse(review.status(retried)["missing"])
        review.event(s, "waive", role, confirmed=True)
        self.complete(s)
        self.assertEqual(review.status(s)["missing"], [role])
        plan = self.feedback(s)
        visible = action.render(s, plan)["payload"]["body"].split("<details>")[0]
        self.assertIn("Incomplete coverage", visible)
        self.assertIn(action.member_name(role), visible)
        with self.assertRaises(ValueError):
            action.preview(s, dict(plan, event="APPROVE"))

    def test_no_available_agent_cannot_complete_without_decision(self):
        s = self.start_run("claude")
        role = review.status(s)["next"][0]
        review.event(s, "fail", role, "unavailable")
        review.event(s, "fail", role, "denied")
        self.assertEqual(s["phase"], "independent")
        self.assertFalse(review.status(s)["next"])
        with self.assertRaises(ValueError):
            review.event(s, "announced")
        with self.assertRaises(ValueError):
            action.preview(s, self.correction())
        with self.assertRaises(ValueError):
            action.preview(s, self.feedback(s))

    def test_plan_locks_before_dispatch_and_binds_every_role_and_repository(self):
        s = self.start_run(planned=False)
        self.assertEqual(review.status(s)["next"], [])
        with self.assertRaises(ValueError):
            review.event(s, "start", "detective", "premature")
        rows = self.assignments(s)
        bad = [rows[1:], rows + [rows[0]], [dict(row, repo=self.pins[0]["repo"]) for row in rows]]
        for change in ({"role": "scout"}, {"repo": "out/of-scope"}, {"id": "../escape"},
                       {"behavior": ""}, {"status": "verified"}, {"behavior": "token=private"}):
            bad.append([dict(rows[0], **change), *rows[1:]])
        for invalid in bad:
            with self.assertRaises(ValueError):
                review.event(s, "plan", value=invalid)
            self.assertFalse(s["obligations"])
        review.event(s, "plan", value=rows)
        review.event(s, "start", rows[0]["role"], "worker")
        with self.assertRaises(ValueError):
            review.event(s, "plan", value=rows)
        with self.assertRaises(ValueError):
            self.cover(s)

    def test_review_events_do_not_certify_obligations_or_leak_analysis_to_scout(self):
        s = self.start_run()
        self.finish_wave(s)
        self.assertTrue(all(r["status"] == "pending" for r in review.coverage_map(s)))
        with self.assertRaises(ValueError):
            self.cover(s)
        review.event(s, "announced")
        with self.assertRaises(ValueError):
            review.event(s, "followup", value="routine")
        observation = dict(id="guardian", status="verified", sources=["p1f1"], evidence="handler.py:8 preserved",
                           excluded="New client feature outside requirements. Chief agreed")
        for change in ({"status": "passed"}, {"id": "unknown"}, {"evidence": ""},
                       {"excluded": "password=secret"}, {"role": "detective"}):
            with self.assertRaises(ValueError):
                review.event(s, "coverage", value=[dict(observation, **change)])
        with self.assertRaises(ValueError):
            review.event(s, "coverage", value=[observation, observation])
        self.assertEqual(s["obligations"]["guardian"]["status"], "pending")
        review.event(s, "coverage", value=[observation])
        self.assertEqual(s["obligations"]["guardian"]["excluded"], observation["excluded"])
        neutral = json.dumps([review.coverage_map(s), review.status(s)])
        self.assertNotIn(observation["evidence"], neutral)
        self.assertNotIn(observation["excluded"], neutral)
        with self.assertRaises(ValueError):
            review.event(s, "followup", value="routine")
        self.cover(s)
        review.event(s, "followup", value="routine")
        self.assertNotIn("scout", s["jobs"])

    def test_scout_recovers_gaps_and_remaining_partial_work_requires_human_decision(self):
        s = self.start_run("claude", limit=1)
        self.finish_wave(s)
        review.event(s, "announced")
        self.cover(s)
        gap = dict(id="guardian", status="partial", evidence="Older client behavior unknown")
        review.event(s, "coverage", value=[gap])
        review.event(s, "followup", value="routine")
        self.assertEqual(review.status(s)["next"], ["scout"])
        with self.assertRaises(ValueError):
            review.event(s, "incomplete", confirmed=True)
        review.event(s, "fail", "scout", "timeout")
        review.event(s, "fail", "scout", "unavailable")
        self.assertFalse(review.status(s)["next"])
        review.event(s, "retry", "scout", confirmed=True)
        self.finish_wave(s)
        with self.assertRaises(ValueError):
            review.event(s, "incomplete")
        with self.assertRaises(ValueError):
            review.verify(s, self.pins, self.packet(s))
        review.event(s, "incomplete", confirmed=True)
        recovered = deepcopy(s)
        review.event(recovered, "coverage", value=[dict(gap, status="verified", sources=["p1f1"], evidence="client.py:2")])
        review.verify(recovered, self.pins, self.packet(recovered))
        self.assertEqual(review.status(recovered)["missing"], [])
        review.event(s, "coverage", value=[dict(gap, status="missing")])
        with self.assertRaises(ValueError):
            review.verify(s, self.pins, self.packet(s))
        review.event(s, "incomplete", confirmed=True)
        review.verify(s, self.pins, self.packet(s))
        self.assertEqual(review.status(s)["missing"], ["guardian"])
        plan = self.feedback(s)
        with self.assertRaises(ValueError):
            action.preview(s, dict(plan, event="APPROVE"))
        self.assertIn("Incomplete coverage", action.render(s, plan)["payload"]["body"])

    def test_late_gap_and_new_finding_trigger_scout_then_skeptical_challenge(self):
        self.pins = self.pins[:1]
        s = self.start_run()
        self.finish_wave(s)
        review.event(s, "announced")
        self.cover(s)
        review.event(s, "followup", value="routine")
        gap = dict(id="advocate", status="missing", evidence="Contract version unresolved")
        review.event(s, "coverage", value=[gap])
        self.assertEqual(review.status(s)["next"], ["scout"])
        self.finish_wave(s)
        review.event(s, "coverage", value=[dict(gap, status="verified", sources=["p1f1"], evidence="Contract line 10")])
        summary = dict(self.packet(s), findings=[{"id": "F1"}])
        with patch.object(evidence, "verify_evidence", return_value=summary):
            with self.assertRaisesRegex(ValueError, "followup"):
                review.verify(s, self.pins, summary)
            self.assertNotIn("evidence", s)
            review.event(s, "capacity", value=2)
            review.event(s, "followup", value="material")
            self.assertEqual(review.status(s)["next"], ["skeptic", "synthesizer"])
            self.finish_wave(s)
            review.verify(s, self.pins, summary)
        self.assertEqual(len(s["jobs"]["scout"]["attempts"]), 1)

    def test_prior_ledger_read_only_except_settlement(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        outgoing = action.render(s, plan)
        s["mode"] = "full-council"
        prior = action.old_publication(s, plan, outgoing, "council")
        self.assertIn("Code Council (code-council)", prior["payload"]["body"])
        self.assertIn("Full Council", prior["payload"]["body"])
        for key in ("schema", "evidence", "obligations"):
            del s[key]
        self.assertEqual(review.status(s)["mode"], "full")
        with self.assertRaises(ValueError):
            review.event(dict(s, phase="analysis"), "followup", value="routine")
        with self.assertRaises(ValueError):
            action.preview(s, plan)
        ref = review.digest(prior)
        self.rows[ref] = dict(status="reserved", run=s["id"], action_hash=ref)
        self.assertEqual(action.settle(s, plan, self.rows, ref, "confirmed"), prior)

    def test_full_gauntlet_clean_single_pr_still_challenges(self):
        s = review.new("sample", self.pins[1:], "claude", comprehensive=True, available=3)
        review.event(s, "plan", value=self.assignments(s))
        self.finish_wave(s)
        review.event(s, "announced")
        self.cover(s)
        review.event(s, "followup", value="routine")
        self.assertEqual(review.status(s)["next"], ["scout", "skeptic", "synthesizer"])
        self.finish_wave(s)
        self.assertEqual(set(s["jobs"]) - set(s["plan"]["reviewers"]), {"scout", "skeptic", "synthesizer"})
        review.verify(s, self.pins[1:], self.packet(s))

    def test_newer_cross_client_preview_invalidates_prior_run_for_same_pr(self):
        first, second = self.complete(self.start_run()), self.complete(self.start_run("claude"))
        plan = self.feedback(first)
        old = action.preview(first, plan)["fingerprint"]
        new_plan = dict(self.feedback(second), summary="Revised feedback")
        current = action.preview(second, new_plan)["fingerprint"]
        with self.assertRaises(ValueError):
            self.claim(first, plan, old)
        self.assertFalse(self.rows)
        self.claim(second, new_plan, current)
        with self.assertRaises(ValueError):
            self.claim(first, plan, old)

    def test_status_notices_are_neutral_and_barrier_is_a_separate_message(self):
        s = self.start_run()
        self.finish_wave(s)
        messages = review.notices(s, "done", "guardian")
        self.assertEqual(len(messages), 2)
        self.assertIn("Guardian", messages[0])
        self.assertIn("Independent investigation is complete", messages[1])
        self.assertEqual(s["phase"], "barrier")
        self.assertNotIn("quota", repr(messages))
        review.event(s, "announced")
        self.assertEqual(len(review.notices(s, "done", "scout")), 1)

    def test_disclosure_and_diff_boundaries(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        plan["comments"] = [dict(finding="F1", path="src/handler.py", line=12, side="RIGHT", body="Accept either key.")]
        with self.assertRaises(ValueError):
            action.preview(s, plan)
        # Stub the checked source coordinate here. Evidence tests exercise real Git blobs.
        plan["assessment"]["findings"] = {"F1": "nonblocking"}
        s["evidence"]["findings"].append(dict(id="F1", repo=self.pins[1]["repo"], number=9, path="src/handler.py",
                                              tree="head", start=12, end=12, inline=True, inline_eligible=True,
                                              raised_by=["detective", "guardian"]))
        rendered = action.preview(s, plan)["preview"]
        self.assertEqual(rendered["payload"]["commit_id"], self.pins[1]["head"])
        body = rendered["payload"]["body"]
        self.assertTrue(body.startswith("@Writer-9\n\n"))
        self.assertEqual(rendered["payload"]["comments"], [
            dict(path="src/handler.py", line=12, side="RIGHT",
                 body="Accept either key.\n\n*Raised by The Detective and The Guardian.*")])
        self.assertIn("not exposed", body)
        self.assertIn("AI review with Git Gauntlet (Codex · Adaptive)", body)
        self.assertIn("The Chief Reviewer", body)
        self.assertIn("The Guardian", body)
        self.assertNotIn("independent-review", body)
        for role in plan["participants"]:
            self.assertIn(action.member_name(role), body)
            bad = deepcopy(plan)
            del bad["participants"][role]
            with self.assertRaises(ValueError):
                action.preview(s, bad)
        for field in plan["participants"]["chief"]:
            bad = deepcopy(plan)
            del bad["participants"]["chief"][field]
            with self.assertRaises(ValueError):
                action.preview(s, bad)
        comment = plan["comments"][0]
        for changes in ({"finding": "F2"}, {"path": "other.py"}, {"line": 0}, {"line": True}, {"line": 11},
                        {"side": "LEFT"}, {"side": "other"}):
            with self.assertRaises(ValueError):
                action.preview(s, dict(plan, comments=[dict(comment, **changes)]))
        with self.assertRaises(ValueError):
            action.preview(s, dict(plan, comments=[comment, comment]))
        with self.assertRaises(ValueError):
            action.preview(s, dict(self.feedback(s, 0), event="REQUEST_CHANGES"))

    def test_only_the_pinned_author_can_open_each_review(self):
        s = self.complete(self.start_run())
        for i, author in enumerate(("Writer-7", "Writer-9")):
            plan = self.feedback(s, i)
            body = action.preview(s, plan)["preview"]["payload"]["body"]
            self.assertTrue(body.startswith(f"@{author}\n\n" + plan["summary"]))
            self.assertEqual(body.count("@"), 1)
            for tag in (author, "tester", "wrong-owner"):
                with self.assertRaises(ValueError):
                    action.preview(s, dict(plan, summary=f"@{tag} Wrong recipient"))
        for author in (None, "deleted[bot]", "other\n@extra"):
            self.pins[1]["author"] = author
            s = self.complete(self.start_run())
            draft = action.preview(s, self.feedback(s))
            self.assertIsNone(draft["fingerprint"])
            self.assertEqual(draft["recommendation"]["allowed_events"], [])
            self.assertNotIn("@", draft["preview"]["payload"]["body"])

    def test_inline_credit_matches_the_finding_and_cannot_change_after_preview(self):
        s = self.complete(self.start_run(technologies=["Task queue"]))
        tech, = s["plan"]["technologies"]
        plan = self.feedback(s)
        plan["assessment"]["findings"] = dict(F1="nonblocking", F2="nonblocking")
        for key, roles in (("F1", ["chief"]), ("F2", [tech, "guardian"])):
            s["evidence"]["findings"].append(dict(id=key, repo=self.pins[1]["repo"], number=9,
                path="src/handler.py", tree="head", start=12, end=12, inline=True, inline_eligible=True,
                raised_by=roles))
            plan["comments"].append(dict(finding=key, path="src/handler.py", line=12, side="RIGHT",
                                         body="Check " + key))
        draft = action.preview(s, plan)
        comments = draft["preview"]["payload"]["comments"]
        self.assertEqual(comments[0]["body"], "Check F1\n\n*Raised by The Chief Reviewer.*")
        self.assertEqual(comments[1]["body"], "Check F2\n\n*Raised by Task queue specialist and The Guardian.*")
        self.assertNotIn(tech, repr(comments))
        repeated = deepcopy(plan)
        repeated["comments"][1]["body"] = repeated["comments"][0]["body"]
        with self.assertRaisesRegex(ValueError, "Duplicate inline comment"):
            action.preview(s, repeated)
        for replacement in ({"raised_by": ["chief"]}, {"finding": "F3"}):
            edited = deepcopy(plan)
            edited["comments"][1].update(replacement)
            with self.assertRaises(ValueError):
                action.preview(s, edited)
        s["evidence"]["findings"][1]["raised_by"] = ["detective"]
        with self.assertRaises(ValueError):
            self.claim(s, plan, draft["fingerprint"])
        self.assertFalse(self.rows)
        del s["evidence"]["findings"][1]["raised_by"]
        with self.assertRaises(ValueError):
            action.preview(s, plan)

    def test_grouped_disclosure_keeps_unknown_models_separate(self):
        s = self.complete(self.start_run(technologies=["Cache invalidation"]))
        plan = self.feedback(s)
        people = plan["participants"]
        for role, person in people.items():
            person.update(tool="Codex", implementation="no")
            if role in ("chief", "guardian"):
                person["model"] = "Model A"
        body = action.render(s, plan)["payload"]["body"]
        self.assertEqual(body.count("Codex"), 1)
        self.assertEqual(body.count("No implementation involvement"), 1)
        self.assertEqual(body.count("Reasoning effort not exposed"), 1)
        self.assertIn(f"<summary>{len(people)} reviewers · Model A (2) · "
                      f"Model not exposed ({len(people)-2})</summary>", body)
        self.assertIn("- **Model A** — The Chief Reviewer, The Guardian\n", body)
        self.assertIn("- **Model not exposed** — The Advocate", body)
        self.assertNotIn("tech-cache", body)
        self.assertIn("Cache invalidation specialist", body)
        self.assertEqual(body.count("\n- "), 2)
        self.assertEqual(body, action.render(s, dict(plan, participants=dict(reversed(people.items()))))
                         ["payload"]["body"])

    def test_mixed_settings_disclose_implementation_and_bind_private_metadata(self):
        s = self.complete(self.start_run("claude"))
        plan = self.feedback(s)
        people = plan["participants"]
        people["chief"].update(model="Model A", reasoning="high", implementation="yes")
        people["extra"] = dict(tool="Other", model="Model A", reasoning="low", implementation="no")
        shown = action.preview(s, plan)
        body = shown["preview"]["payload"]["body"]
        visible = body.split("<details>")[0]
        self.assertIn("Implementation involvement", visible)
        for value in ("yes (1)", "unknown (", "no (1)"):
            self.assertIn(value, visible)
        self.assertIn("Tool Other · Model A · Reasoning low · Implementation no** — extra", body)
        self.assertIn("Reasoning high · Implementation yes** — The Chief Reviewer", body)
        for key in ("model", "implementation", "reasoning", "tool"):
            changed = deepcopy(plan)
            changed["participants"]["chief"][key] = "changed"
            with self.assertRaises(ValueError):
                self.claim(s, changed, shown["fingerprint"])
        self.assertFalse(self.rows)

    def test_shared_settings_do_not_repeat_and_approval_covers_tool_alias(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        for person in plan["participants"].values():
            person.update(model="Model A", reasoning="medium", implementation="no")
        shown = action.preview(s, plan)
        body = shown["preview"]["payload"]["body"]
        for text in ("Model A", "medium", "Codex", "implementation"):
            self.assertEqual(body.count(text), 1)
        self.assertNotIn("\n- ", body)
        for person in plan["participants"].values():
            person["tool"] = "Codex"
        self.assertEqual(body, action.render(s, plan)["payload"]["body"])
        with self.assertRaises(ValueError):
            self.claim(s, plan, shown["fingerprint"])

    def test_disclosure_labels_cannot_end_the_details_or_create_extra_items(self):
        s = self.complete(self.start_run(technologies=["Queue </details> & **worker**"]))
        plan = self.feedback(s)
        plan["participants"]["chief"]["model"] = "Test </summary></details>"
        body = action.render(s, plan)["payload"]["body"]
        self.assertEqual(body.count("</details>"), 1)
        self.assertEqual(body.count("</summary>"), 1)
        self.assertIn("Queue &lt;/details&gt; &amp;", body)
        self.assertNotIn("**worker**", body)

    def test_expanded_gauntlet_receipt_settles_exactly_and_blocks_compact_retry(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        shown = action.preview(s, plan)
        prior = deepcopy(shown["preview"])
        lines = ["AI review with Git Gauntlet (git-gauntlet) · Codex · Adaptive"]
        for role in sorted(plan["participants"]):
            lines.append(f"- {action.member_name(role)} — tool codex, model not exposed, "
                         "reasoning not exposed, implementation unknown")
        prior["payload"]["body"] = plan["summary"] + "\n\n" + "\n".join(lines)
        ref = review.digest(prior)
        self.rows[ref] = dict(status="reserved", run=s["id"], action_hash=ref)
        with self.assertRaises(ValueError):
            action.settle(s, dict(plan, summary="Other"), self.rows, ref, "confirmed")
        self.assertEqual(action.settle(s, plan, self.rows, ref, "confirmed"), prior)
        with self.assertRaisesRegex(ValueError, "prior release"):
            self.claim(s, plan, shown["fingerprint"])

    def test_disclosure_for_old_run_and_unsettled_publication(self):
        s = self.complete(self.start_run("claude", comprehensive=True))
        s["mode"] = "comprehensive"
        plan = self.feedback(s)
        shown = action.preview(s, plan)
        body = shown["preview"]["payload"]["body"]
        self.assertIn("Git Gauntlet (Claude Code · Full Gauntlet)", body)
        self.assertIn("The Scout", body)
        prior = deepcopy(shown["preview"])
        original = "AI review with independent-review (claude, comprehensive mode)."
        participants = plan["participants"]
        lines = ["- " + role + " — " + ", ".join(f"{k} {v}" for k, v in participants[role].items())
                 for role in sorted(participants)]
        prior["payload"]["body"] = "\n".join([plan["summary"], "", original, *lines])
        ref = review.digest(prior)
        self.rows[ref] = dict(status="reserved", run=s["id"], target_hash=review.digest(plan["target"]),
                              action_hash=ref, kind="publish")
        with self.assertRaises(ValueError):
            action.settle(s, dict(plan, summary="Changed"), self.rows, ref, "confirmed")
        self.assertEqual(action.settle(s, plan, self.rows, ref, "confirmed"), prior)
        with self.assertRaises(ValueError):
            self.claim(s, plan, shown["fingerprint"])

    def test_prior_release_preview_cannot_authorize_actions_after_upgrade(self):
        s = self.complete(self.start_run())
        plan = self.correction()
        nonce = "old-preview"
        s["drafts"][plan["target"]] = nonce
        review.save(review.preview_path(plan["target"]), review.digest(nonce))
        fields = [s["id"], s["revision"], action.render(s, plan), nonce]
        for old in (fields, ["git-gauntlet", *fields]):
            with self.assertRaises(ValueError):
                self.claim(s, plan, review.digest(old))
        self.assertFalse(self.rows)

    def test_human_flag_required_before_real_provider_or_reservation(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        key = action.preview(s, plan)["fingerprint"]
        review.save(review.filename(s["id"]), s)
        args = ["action.py", "claim", s["id"], key]
        with patch.object(sys, "argv", args), patch.object(sys, "stdin", io.StringIO(json.dumps(plan))), \
                patch.object(action.scope, "GitHub") as host, contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as exit_code:
            action.main()
        self.assertEqual(exit_code.exception.code, 2)
        host.assert_not_called()
        self.assertFalse((review.home() / "reservations.json").exists())

    def test_mixed_ownership_separate_previews_and_exact_approval(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        with self.assertRaises(ValueError):
            action.preview(s, self.correction(1))
        with self.assertRaises(ValueError):
            self.claim(s, plan, "")
        approval = action.preview(s, plan)["fingerprint"]
        other = self.feedback(s, 0)
        other_approval = action.preview(s, other)["fingerprint"]
        for changed, token in ((plan, "forged"), (plan, other_approval), (other, approval),
                               (dict(plan, event="APPROVE"), approval),
                               (dict(plan, summary="Replace all keys"), approval),
                               (dict(plan, summary="Different"), approval)):
            with self.assertRaises(ValueError):
                self.claim(s, changed, token)
        self.assertFalse(self.rows)
        self.claim(s, plan, approval)
        self.claim(s, other, other_approval)
        self.assertEqual(len(self.rows), 2)

    def test_revalidate_entire_scope_at_verification_and_claim(self):
        s = self.start_run()
        self.finish_wave(s)
        review.event(s, "announced")
        self.cover(s)
        review.event(s, "followup", value="routine")
        self.finish_wave(s)
        changed = deepcopy(self.pins)
        changed[0]["head"] = "c"*40
        with self.assertRaises(ValueError):
            review.verify(s, changed, self.packet(s))
        self.assertEqual(s["phase"], "checking")
        review.verify(s, self.pins, self.packet(s))
        plan = self.feedback(s)
        approval = action.preview(s, plan)["fingerprint"]
        for key, value in (("base", "c"*40), ("head", "d"*40), ("head_ref", "other"),
                           ("state", "CLOSED"), ("requirements_sha256", "f"*64),
                           ("viewer", "other"), ("author", "different"), ("relationship", "author")):
            changed = deepcopy(self.pins)
            changed[0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.claim(s, plan, approval, changed)
        self.assertFalse(self.rows)

    def test_uncertain_publication_is_reserved_and_confirmed_is_deduplicated_across_runs(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        token = action.preview(s, plan)["fingerprint"]
        ref = self.claim(s, plan, token)["reservation"]
        self.assertNotIn(plan["target"], s["drafts"])
        with self.assertRaises(ValueError):
            action.settle(s, plan, self.rows, ref, "uncertain")
        alternative = dict(plan, summary="Revised text for this target")
        other_token = action.preview(s, alternative)["fingerprint"]
        with self.assertRaises(ValueError):
            self.claim(s, alternative, other_token)
        with self.assertRaises(ValueError):
            self.claim(s, plan, token)
        with self.assertRaises(ValueError):
            action.settle(s, dict(plan, summary="Changed"), self.rows, ref, "confirmed")
        action.settle(s, plan, self.rows, ref, "confirmed")
        again = self.complete(self.start_run())
        other = action.preview(again, plan)["fingerprint"]
        with self.assertRaises(ValueError):
            self.claim(again, plan, other)
        self.assertEqual(self.rows[ref]["status"], "confirmed")

    def test_verified_absence_requires_new_preview(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        token = action.preview(s, plan)["fingerprint"]
        ref = self.claim(s, plan, token)["reservation"]
        action.settle(s, plan, self.rows, ref, "absent")
        with self.assertRaises(ValueError):
            self.claim(s, plan, token)
        fresh = action.preview(s, plan)["fingerprint"]
        self.assertNotEqual(token, fresh)
        with self.assertRaises(ValueError):
            self.claim(s, plan, token)
        self.claim(s, plan, fresh)

    def test_absent_settlement_retires_earlier_previews_in_other_runs(self):
        a, b = self.complete(self.start_run()), self.complete(self.start_run())
        plan = self.feedback(a)
        token = action.preview(a, plan)["fingerprint"]
        ref = self.claim(a, plan, token)["reservation"]
        premature = action.preview(b, plan)["fingerprint"]
        action.settle(a, plan, self.rows, ref, "absent")
        with self.assertRaises(ValueError):
            self.claim(b, plan, premature)
        self.claim(b, plan, action.preview(b, plan)["fingerprint"])

    def test_reverting_changed_draft_cannot_resurrect_previous_authorization(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        initial = action.preview(s, plan)["fingerprint"]
        replacement = action.preview(s, dict(plan, event="APPROVE"))["fingerprint"]
        reverted = action.preview(s, plan)["fingerprint"]
        for token in (initial, replacement):
            with self.assertRaises(ValueError):
                self.claim(s, plan, token)
        self.assertFalse(self.rows)
        self.claim(s, plan, reverted)

    def test_ambiguous_attribution_cannot_correct_or_approve(self):
        self.pins[0]["relationship"] = "unknown"
        s = self.complete(self.start_run())
        for plan in (self.correction(), dict(self.feedback(s, 0), event="APPROVE")):
            with self.assertRaises(ValueError):
                action.preview(s, plan)
        self.assertFalse(s["drafts"])

    def test_invalid_or_out_of_scope_pin_cannot_start(self):
        for changed in ({"state": "CLOSED"}, {"head": "01234"}, {"provider": "unsupported"},
                        {"repo": "elsewhere/project", "url": "https://github.com/elsewhere/project/pull/7"},
                        {"url": self.pins[1]["url"]}, {"requirements_sha256": ""}):
            with self.subTest(change=changed), self.assertRaises(ValueError):
                review.new("sample", [dict(self.pins[0], **changed)], "codex")

    def test_mandatory_rediscovery_if_profile_loses_coverage(self):
        s = self.complete(self.start_run())
        plan = self.feedback(s)
        approval = action.preview(s, plan)["fingerprint"]
        with edit("sample") as profile:
            del profile["repos"][self.pins[0]["repo"]]["areas"][AREAS[0]]
        with self.assertRaises(ValueError):
            self.claim(s, plan, approval)
        with self.assertRaises(ValueError):
            self.start_run()
        self.assertFalse(self.rows)

    def test_push_requires_matching_local_work_and_distinct_authorization(self):
        s = self.complete(self.start_run())
        local = self.correction()
        push = dict(local, kind="push", commit="c"*40,
                    verifier=dict(handle="fixture-check", commit="c"*40, status="verified"),
                    validation="Both contract versions passed")
        with self.assertRaises(ValueError):
            action.preview(s, push)
        key = action.preview(s, local)["fingerprint"]
        ref = self.claim(s, local, key)["reservation"]
        with self.assertRaises(ValueError):
            action.preview(s, push)
        action.settle(s, local, self.rows, ref, "confirmed")
        for change in ({"changes": ["Other correction"]}, {"commit": local["head"]},
                       {"target": self.pins[1]["url"], "head": self.pins[1]["head"]},
                       {"branch": "main"}, {"verifier": ""}, {"validation": ""},
                       {"verifier": "checked"}, {"verifier": dict(push["verifier"], status="failed")},
                       {"verifier": dict(push["verifier"], handle="fixture-1")},
                       {"verifier": dict(push["verifier"], commit="f"*40)}):
            with self.assertRaises(ValueError):
                action.preview(s, dict(push, **change))
        new_key = action.preview(s, push)["fingerprint"]
        with self.assertRaises(ValueError):
            self.claim(s, push, key)
        with self.assertRaises(ValueError):
            self.claim(s, dict(push, commit="d"*40), new_key)
        changed = deepcopy(self.pins)
        changed[0]["head_ref"] = "other-branch"
        with self.assertRaises(ValueError):
            self.claim(s, push, new_key, changed)
        approved = self.claim(s, push, new_key)["action"]
        self.assertEqual((approved["destination"], approved["branch"]),
                         (self.pins[0]["head_repo"], self.pins[0]["head_ref"]))


if __name__ == "__main__":
    unittest.main()

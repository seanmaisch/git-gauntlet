"""Historical investigations use a disposable Git repository and an offline GitHub CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared/scripts"))
import follow_up
import incident
import profile_store as store
import review


REPO = "fixture/manual"
RUN = "c" * 20


class IncidentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.path = Path(work.name).resolve()
        env = dict(PATH=os.environ["PATH"], HOME=str(cls.path),
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME="fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
                   GIT_COMMITTER_NAME="fixture", GIT_COMMITTER_EMAIL="test@example.invalid")

        def git(*args):
            return subprocess.check_output(["git", *args], text=True, cwd=cls.path, env=env).strip()

        git("init", "-q")
        cls.heads = []
        for text in ("Allow zero", "Assume a minimum of one", "Preserve zero"):
            (cls.path / "guide.txt").write_text(text)
            git("add", "guide.txt")
            git("commit", "-qm", text)
            cls.heads.append(git("rev-parse", "HEAD"))
        cls.merge = git("commit-tree", "HEAD^{tree}", "-p", cls.heads[1], "-p", cls.heads[2], "-m", "merge")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.fixture = root / "responses.json"
        self.gh = root / "gh"
        self.gh.write_text("""#!/usr/bin/env python3
import json, sys, os
assert sys.argv[1:] == ['api','--hostname','github.com','graphql','--input','-']
q = json.load(sys.stdin)
assert q['query'].startswith('query')
assert not any(word in q['query'] for word in ('mutation','reviews','comments','body','author'))
data = {'viewer':{'login':'tester'}}
if 'variables' in q:
    v = q['variables']
    assert v['owner']=='fixture' and v['name']=='manual'
    data['repository']={'nameWithOwner':'fixture/manual',
        'pullRequest':json.load(open(os.environ['FIXTURE']))[str(v['n'])]}
print(json.dumps({'data':data}))
""")
        self.gh.chmod(0o700)
        env = patch.dict(os.environ, {"GIT_GAUNTLET_HOME": str(root / "private"),
                                     "PATH": str(root) + os.pathsep + os.environ["PATH"],
                                     "FIXTURE": str(self.fixture)})
        env.start()
        self.addCleanup(env.stop)
        self.prs = {n: dict(number=n, state=state, baseRefOid=self.heads[n-1], headRefOid=self.heads[n])
                    for n, state in ((1, "CLOSED"), (2, "MERGED"))}
        self.fixture.write_text(json.dumps(self.prs))
        with store.edit("demo", create=True) as profile:
            profile.update(store.new("tester", [], [], 5))
            profile["repos"][REPO] = dict(path=str(self.path), scan=dict(rev=self.heads[2]))
        self.pin = dict(provider="github", state="OPEN", repo=REPO, viewer="tester", number=1,
                        url=f"https://github.com/{REPO}/pull/1", paths=["guide.txt"], deleted=[],
                        base=self.heads[0], merge_base=self.heads[0], head=self.heads[1])

    def prior(self, **changes):
        pins = [self.pin]
        run = dict(id=RUN, profile="demo", profile_instance=review.instance("demo"), schema=2,
                   phase="verified", pins=pins, revision=review.digest(pins),
                   jobs={"detective": dict(state="reported", files=["p1f1"], attempts=["secret"])},
                   obligations={"o1": dict(repo=REPO, role="detective", status="verified", evidence="secret")},
                   evidence=dict(revision=review.digest(pins), findings=[dict(id="private-prior", repo=REPO)]))
        run.update(changes)
        review.save(review.filename(RUN), run)
        return run

    def test_closed_and_merged_pins_without_unearned_attribution(self):
        data = incident.inspect_incident("demo", REPO, fix=2, original=1)
        self.assertIn("gap", data)
        self.assertNotIn("candidate", data)
        for tag, idx in (("original", 1), ("fix", 2)):
            self.assertEqual(data[tag]["paths"], ["guide.txt"])
            self.assertEqual(data[tag]["head"], self.heads[idx])
            self.assertEqual(data[tag]["merge_base"], self.heads[idx-1])
        self.assertNotIn("Preserve zero", json.dumps(data))
        self.prs[2]["baseRefOid"] = self.heads[2]
        self.fixture.write_text(json.dumps(self.prs))
        self.assertIn("gap", incident.inspect_incident("demo", REPO, fix=2)["fix"])

    def test_recover_only_proven_parent_pair_and_preserve_source_head(self):
        self.prs[2].update(baseRefOid=self.merge, mergeCommit=dict(oid=self.merge))
        self.fixture.write_text(json.dumps(self.prs))
        fix = incident.inspect_incident("demo", REPO, fix=2)["fix"]
        self.assertNotIn("gap", fix)
        self.assertEqual(fix["head"], self.heads[2])
        self.assertEqual(fix["reported_base"], self.merge)
        self.assertEqual(fix["base"], self.heads[1])
        self.assertEqual(fix["integrated_paths"], ["guide.txt"])
        self.prs[2]["mergeCommit"]["oid"] = self.heads[2]
        self.fixture.write_text(json.dumps(self.prs))
        self.assertIn("gap", incident.inspect_incident("demo", REPO, fix=2)["fix"])

    def test_coverage_only_after_explicit_replay_without_report_text(self):
        self.prior()
        self.assertNotIn("coverage", incident.inspect_incident("demo", REPO, run_id=RUN))
        result = incident.inspect_incident("demo", REPO, run_id=RUN, after_replay=True)["coverage"]
        self.assertEqual(result["jobs"]["detective"], dict(state="reported", files=["p1f1"]))
        self.assertEqual(result["obligations"]["o1"]["status"], "verified")
        self.assertEqual(result["finding_ids"], ["private-prior"])
        self.assertNotIn("secret", json.dumps(result))
        with self.assertRaises(ValueError):
            incident.inspect_incident("demo", REPO, fix=2, after_replay=True)

    def test_verified_candidate_stays_separate_from_live_pr_and_feedback_is_offline(self):
        follow_up.remember(self.prior())
        self.prs[1]["headRefOid"] = self.heads[2]
        self.fixture.write_text(json.dumps(self.prs))
        data = incident.inspect_incident("demo", REPO, original=1)
        self.assertEqual(data["candidate"], dict(run=RUN, head=self.heads[1]))
        self.assertEqual(data["original"]["head"], self.heads[2])
        self.assertIn("gap", data)
        self.assertNotIn("private-prior", json.dumps(data))
        with patch.object(incident.scope.GitHub, "_request", side_effect=AssertionError):
            result = incident.inspect_incident("demo", REPO, run_id=RUN)
        self.assertEqual(result["reviewed"]["head"], self.heads[1])
        self.assertNotIn("private-prior", json.dumps(result))
        with self.assertRaises(ValueError):
            incident.inspect_incident("demo", REPO, original=2, run_id=RUN)

    def test_reject_unverified_tampered_revoked_and_reset_runs(self):
        for changes in (dict(phase="checking"), dict(profile="elsewhere"), dict(revision="f"*64),
                        dict(evidence=dict(revision="f"*64, findings=[]))):
            self.prior(**changes)
            with self.assertRaises(ValueError):
                incident.verified_run("demo", REPO, RUN)
        self.pin["viewer"] = "other"
        self.prior()
        with self.assertRaises(ValueError):
            incident.verified_run("demo", REPO, RUN)
        self.pin["viewer"] = "tester"
        self.prior()
        with store.edit("demo") as profile:
            profile["salt"] = "replacement"
        with self.assertRaises(ValueError):
            incident.verified_run("demo", REPO, RUN)
        self.prior()
        with store.edit("demo") as profile:
            del profile["repos"][REPO]
        with self.assertRaises(ValueError):
            incident.verified_run("demo", REPO, RUN)

    def test_require_authorized_scope_and_matching_viewer_before_query(self):
        with patch.object(incident.scope.GitHub, "_request", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                incident.inspect_incident("demo", "foreign/sample", fix=1)
            with self.assertRaises(ValueError):
                incident.inspect_incident("demo", REPO, fix=1, original=1)
            with patch.object(incident.scope.GitHub, "viewer", return_value="other"):
                with self.assertRaises(ValueError):
                    incident.inspect_incident("demo", REPO, fix=2)

    def learning_case(self):
        with store.edit("demo") as profile:
            profile["repos"][REPO].update(areas=dict.fromkeys(store.AREAS), lessons={})
        return dict(kind="miss", cause="coverage", run=RUN, summary="Zero was accepted",
                    evidence="The changed guide omits zero", reproduction="Compare supported values",
                    replay="passed", trial="Original detected and corrected control defended",
                    rule=dict(id="zero", version=1, status="active", title="Zero support",
                              reviewers=["custodian"], match=dict(paths=["guide.txt"]),
                              question="What happens with zero?", exception="An earlier check can enforce a minimum."))

    def test_attributed_feedback_binds_actual_run_finding_and_profile(self):
        import learning
        row = self.learning_case()
        self.prior()
        for bad in (dict(row, run=None, fix=2), dict(row, reproduction=""), dict(row, replay="failed"),
                    dict(row, kind="false-positive"), dict(row, kind="false-positive", finding="unknown")):
            with self.assertRaises(ValueError):
                learning.preview("demo", REPO, bad)
        row.update(kind="false-positive", finding="private-prior")
        token = learning.preview("demo", REPO, row)[0]["fingerprint"]
        with store.edit("demo") as profile:
            profile["salt"] = "replacement"
        with self.assertRaises(ValueError):
            learning.save("demo", REPO, row, token, True)

    def test_additive_specialist_rule_version_and_revocation(self):
        import learning
        import guidance
        import roster
        self.prior()
        row = self.learning_case()
        def retain():
            preview = learning.preview("demo", REPO, row)[0]
            learning.save("demo", REPO, row, preview["fingerprint"], True)
        retain()
        with self.assertRaises(ValueError):
            retain()
        plan = roster.plan([], [], [])
        guidance.prepare("demo", [self.pin], [], plan)
        self.assertEqual(set(plan["reviewers"]), set(roster.CORE) | {"custodian"})
        run = dict(profile="demo", pins=[self.pin], plan=plan)
        self.assertEqual(guidance.questions(run, "custodian"), [row["rule"]["question"]])
        self.assertNotIn(row["summary"], json.dumps(plan))
        row["rule"].update(status="retired", version=2)
        retain()
        with self.assertRaises(ValueError):
            guidance.questions(run, "custodian")
        plan = roster.plan([], [], [])
        guidance.prepare("demo", [self.pin], [], plan)
        self.assertNotIn("guidance", plan)

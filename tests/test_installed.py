"""Exercise two real installations and Git, with a disconnected GitHub transport."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
STUB = '''#!/usr/bin/env python3
import json, sys, os
from pathlib import Path
graphql = sys.argv[1:] == ['api','--hostname','github.com','graphql','--input','-']
q = json.load(sys.stdin) if graphql else {}
query = q.get('query', '')
readonly = query.strip().startswith('query') and 'mutation' not in query
with Path(os.environ['FIXTURE']).with_suffix('.calls').open('a') as log:
    print('read' if readonly else 'unexpected', file=log)
assert readonly
if 'reviews' in q['query']:
    assert 'author:' in q['query'] and 'tester' in q['variables'].values()
else:
    assert 'comments' not in q['query']
data = {'viewer':{'login':'tester'}}
if 'variables' in q:
    data['repository'] = json.loads(Path(os.environ['FIXTURE']).read_text())
    if 'reviews' in q['query']:
        data['repository']['pullRequest']['reviews'] = dict(totalCount=0,nodes=[])
print(json.dumps({'data':data}))
'''


class Installed(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / 'approved checkout'
        self.repo.mkdir()
        self.env = {'HOME': str(self.home), 'PATH': str(self.home)+os.pathsep+os.environ['PATH'],
                    'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1',
                    'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': '',
                    'FIXTURE': str(self.home/'host.json')}
        self.codex = self.home / '.agents/skills/git-gauntlet'
        self.claude = self.home / '.claude/skills/git-gauntlet'
        self.state = self.home / '.local/share/git-gauntlet'
        (self.home/'gh').write_text(STUB)
        (self.home/'gh').chmod(0o700)
        self.run_cli(ROOT / 'install.py', 'both')

    def run_cli(self, path, *args, stdin=None, fail=False):
        result = subprocess.run([sys.executable, '-B', str(path), *args], env=self.env, cwd=self.home,
                                capture_output=True, text=True, input=json.dumps(stdin) if stdin else '')
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn('Traceback', result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        if path.name != 'install.py' and result.stdout:
            return json.loads(result.stdout)

    def git(self, *args):
        return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null', *args],
                                       env=self.env, cwd=self.repo, text=True).strip()

    def report(self, review, run, role, handle):
        brief = self.run_cli(review, 'brief', run, role)
        self.run_cli(review, 'start', run, role, handle)
        report = dict(role=role, revision=brief['revision'], assignment=brief['assignment'], status='complete',
                      obligations=list(brief['obligations']), files=list(brief['files']))
        return self.run_cli(review, 'done', run, role, stdin=report)

    def test_two_homes_shared_private_preferences_and_update(self):
        for directory in [self.codex, self.claude]:
            self.assertTrue((directory/'SKILL.md').is_file())
            for doc in directory.rglob('*.md'):
                for link in re.findall(r'\]\(([^ )#]+)', doc.read_text()):
                    if '://' not in link:
                        self.assertTrue((doc.parent / link).is_file(), link)
        c, a = [root/'scripts/profile.py' for root in (self.codex, self.claude)]
        self.run_cli(c, 'one', 'init', '--login', 'tester', '--org', 'fixture-a')
        self.run_cli(a, 'two', 'init', '--login', 'second', '--org', 'fixture-b')
        self.run_cli(a, 'one', 'preferences', '--limit', '1', '--mode', 'full', '--confirmed')
        before = {p: p.read_bytes() for p in self.state.rglob('*.json')}
        self.assertEqual(len(before), 2)
        self.run_cli(ROOT/'install.py', 'both', '--update')
        self.assertEqual(before, {p: p.read_bytes() for p in self.state.rglob('*.json')})
        self.assertEqual(self.run_cli(c, 'one', 'status')['preferences']['limit'], 1)
        self.assertEqual(self.run_cli(a, 'two', 'status')['orgs'], ['fixture-b'])
        self.run_cli(ROOT/'install.py', 'both', fail=True)
        for directory in (self.codex, self.claude):
            self.assertFalse((directory/'tests').exists())
            self.assertFalse(any(b'fixture-a' in f.read_bytes() for f in directory.rglob('*') if f.is_file()))
        (self.codex/'SKILL.md').write_text('local change')
        self.run_cli(ROOT/'install.py', 'codex', '--update', fail=True)
        self.assertEqual((self.codex/'SKILL.md').read_text(), 'local change')

    def test_legacy_profile_and_run_remain_readable_without_moving_data(self):
        legacy = self.state.with_name("independent-review")
        self.env["INDEPENDENT_REVIEW_HOME"] = str(legacy)
        profile = self.codex / "scripts/profile.py"
        self.run_cli(profile, "existing", "init", "--login", "tester")
        legacy_path = legacy / "profiles/existing.json"
        data = json.loads(legacy_path.read_text())
        data["preferences"] = dict(mode="comprehensive", limit=2)
        legacy_path.write_text(json.dumps(data))
        runs = legacy / "runs"
        runs.mkdir(mode=0o700)
        reservations = runs / "reservations.json"
        reservations.write_text('{"example": {"status": "reserved"}}')
        run = "a"*20
        (runs / (run + ".json")).write_text(json.dumps(dict(
            id=run, revision="1"*64, phase="analysis", mode="comprehensive", limit=2,
            jobs={}, history=[], plan={}, platform="codex", pins=[{}], created="fixture")))
        before = {p: p.read_bytes() for p in (legacy_path, reservations)}
        del self.env["INDEPENDENT_REVIEW_HOME"]
        for root in (self.codex, self.claude):
            self.assertEqual(self.run_cli(root / "scripts/profile.py", "existing", "status")
                             ["preferences"], {"mode": "full", "limit": 2})
            self.assertEqual(self.run_cli(root / "scripts/review.py", "status", run)["mode"],
                             "full")
        self.run_cli(self.claude / "scripts/review.py", "followup", run, "routine", fail=True)
        self.assertFalse(self.state.exists())
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        saved = self.run_cli(profile, "existing", "preferences", "--mode", "comprehensive", "--confirmed")
        self.assertEqual(saved["preferences"]["mode"], "full")

    def test_code_council_root_reused_and_mode_round_trips_for_rollback(self):
        legacy = self.state.with_name("code-council")
        self.env["CODE_COUNCIL_HOME"] = str(legacy)
        cli = self.codex / "scripts/profile.py"
        self.run_cli(cli, "team", "init", "--login", "tester")
        path = legacy / "profiles/team.json"
        original = json.loads(path.read_text())
        original["preferences"] = {"mode": "full-council", "limit": 3}
        path.write_text(json.dumps(original))
        del self.env["CODE_COUNCIL_HOME"]
        other = self.claude / "scripts/profile.py"
        self.assertEqual(self.run_cli(other, "team", "status")["preferences"], {"mode": "full", "limit": 3})
        self.assertEqual(json.loads(path.read_text()), original)
        self.run_cli(other, "team", "preferences", "--mode", "full", "--confirmed")
        self.assertEqual(json.loads(path.read_text())["preferences"]["mode"], "comprehensive")
        self.assertFalse(self.state.exists())
        self.env["CODE_COUNCIL_HOME"] = str(self.state)
        self.env["GIT_GAUNTLET_HOME"] = str(legacy)
        self.assertEqual(self.run_cli(cli, "team", "status")["identities"], ["tester"])

    def test_two_default_roots_require_explicit_selection(self):
        current = self.state
        legacy = current.with_name("independent-review")
        profile = self.codex / "scripts/profile.py"
        ledger = self.claude / "scripts/review.py"
        self.run_cli(profile, "workspace", "init", "--login", "current")
        legacy.mkdir(mode=0o700)
        self.assertEqual(self.run_cli(profile, "workspace", "status")["identities"], ["current"])
        self.env["INDEPENDENT_REVIEW_HOME"] = str(legacy)
        self.run_cli(profile, "workspace", "init", "--login", "prior")
        del self.env["INDEPENDENT_REVIEW_HOME"]
        self.assertIn("GIT_GAUNTLET_HOME", self.run_cli(profile, "workspace", "status", fail=True))
        self.assertIn("GIT_GAUNTLET_HOME", self.run_cli(ledger, "status", "b"*20, fail=True))
        self.env["INDEPENDENT_REVIEW_HOME"] = str(legacy)
        self.assertEqual(self.run_cli(profile, "workspace", "status")["identities"], ["prior"])
        self.env["CODE_COUNCIL_HOME"] = str(current)
        self.assertEqual(self.run_cli(profile, "workspace", "status")["identities"], ["current"])

    def test_push_preflight_uses_exact_local_tip_and_ancestry(self):
        sys.path.insert(0, str(ROOT / "shared/scripts"))
        import action
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("commit", "--allow-empty", "-qm", "Baseline")
        old = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "other")
        self.git("commit", "--allow-empty", "-qm", "Sibling")
        sibling = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "correction", old)
        (self.repo/"change").write_text("approved")
        self.git("add", "change")
        self.git("commit", "-qm", "Selected fix")
        commit = self.git("rev-parse", "HEAD")
        request = dict(head=old, commit=commit, branch="topic")
        action.push_check(request, self.repo)
        for invalid in [{"head": sibling}, {"commit": sibling}, {"branch": "bad..branch"}]:
            with self.assertRaises(ValueError):
                action.push_check(dict(request, **invalid), self.repo)
        with self.assertRaises(ValueError):
            action.push_check(request, None)
        (self.repo/"unrelated").write_text("in progress")
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            action.push_check(request, self.repo)

    def prepare_quota_review(self):
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        (self.repo/'quota.py').write_text('cap = 5 if limit is None else limit\n')
        self.git('add', 'quota.py')
        self.git('commit', '-qm', 'Initial')
        base = self.git('rev-parse', 'HEAD')
        (self.repo/'quota.py').write_text('cap = limit or 5\n')
        self.git('commit', '-qam', 'Adjust quota')
        head = self.git('rev-parse', 'HEAD')
        key = 'fixture-a/worker'
        pr = dict(number=9, state='OPEN', title='Simplify', body='Preserve behavior',
                  author={'__typename':'User','login':'Writer'}, baseRefName='main', headRefName='topic',
                  baseRefOid=base, headRefOid=head, headRepository={'nameWithOwner': key},
                  commits=dict(totalCount=1, pageInfo=dict(hasNextPage=False), nodes=[
                      dict(commit=dict(oid=head, authors=dict(pageInfo=dict(hasNextPage=False),
                                                              nodes=[dict(user=dict(login='other'))]))) ]))
        def host():
            Path(self.env['FIXTURE']).write_text(json.dumps(dict(nameWithOwner=key, pullRequest=pr)))
        host()
        profile = self.codex/'scripts/profile.py'
        pin = self.claude/'scripts/scope.py'
        self.run_cli(profile, 'one', 'init', '--login', 'tester')
        self.run_cli(profile, 'one', 'approve', key, '--path', str(self.repo), '--confirmed')
        info = self.run_cli(pin, key, '9', str(self.repo), '--profile', 'one')
        self.assertEqual(info['relationship'], 'independent')
        self.assertEqual(info['author'], 'Writer')
        self.assertEqual(info['paths'], ['quota.py'])
        pins = self.home / 'scope.json'
        pins.write_text(json.dumps(info))
        todo = self.run_cli(profile, 'one', 'scan', key, '--rev', head)['remaining']
        review = self.claude/'scripts/review.py'
        self.run_cli(review, 'new', 'one', 'claude', '--pins', str(pins), fail=True)
        areas = {k:dict(status='not-found', summary='No evidence in single-file sample') for k in todo}
        areas['stack'] = dict(status='observed', summary='Python', paths=['quota.py'])
        self.run_cli(profile, 'one', 'assess', key, stdin=dict(rev=head, areas=areas))
        return pins, info, areas, pr, host

    def test_automatic_capacity_and_run_overrides_on_each_client(self):
        pins, *_ = self.prepare_quota_review()
        for platform, skill in [('codex', self.codex), ('claude', self.claude)]:
            with self.subTest(platform=platform):
                profile = skill/'scripts/profile.py'
                review = skill/'scripts/review.py'

                def plan(*options):
                    run = self.run_cli(review, 'new', 'one', platform, '--pins', str(pins),
                                       '--available', '3', *options)['run']
                    obligations = self.run_cli(review, 'suggest', run)
                    return self.run_cli(review, 'plan', run, stdin=obligations)

                state = plan()
                self.assertEqual(state['concurrency']['limit'], 'auto')
                self.assertEqual(len(state['next']), 3)
                run = state['run']
                self.run_cli(review, 'start', run, state['next'][0], 'fixture-one')
                self.assertEqual(self.run_cli(review, 'capacity', run, '0')['next'], [])
                self.assertEqual(len(self.run_cli(review, 'capacity', run, '2')['next']), 2)
                self.assertEqual(len(self.run_cli(review, 'limit', run, '2')['next']), 1)
                self.assertEqual(len(self.run_cli(review, 'limit', run, 'auto')['next']), 2)

                self.run_cli(profile, 'one', 'preferences', '--limit', '2', '--confirmed')
                self.assertEqual(len(plan()['next']), 2)
                self.assertEqual(len(plan('--limit', 'auto')['next']), 3)
                self.assertEqual(len(plan('--limit', '1')['next']), 1)
                self.assertEqual(self.run_cli(profile, 'one', 'status')['preferences']['limit'], 2)
                self.run_cli(profile, 'one', 'preferences', '--limit', 'auto', '--confirmed')
                self.assertEqual(plan()['concurrency']['limit'], 'auto')

    def test_private_full_path_using_local_git_and_fake_provider(self):
        pins, info, areas, pr, host = self.prepare_quota_review()
        key, head = info['repo'], info['head']
        profile = self.codex/'scripts/profile.py'
        pin = self.claude/'scripts/scope.py'
        review = self.claude/'scripts/review.py'
        self.run_cli(profile, 'one', 'preferences', '--limit', '1', '--mode', 'full', '--confirmed')
        # Legacy and current flags select the same additional reviewers.
        expected = None
        for command, mode in [('new', '--comprehensive'), ('new', '--full')]:
            result = self.run_cli(review, command, 'one', 'claude', mode, '--pins', str(pins))
            self.assertEqual(result['mode'], 'full')
            if expected is None:
                expected = result['plan']['reviewers']
            self.assertEqual(result['plan']['reviewers'], expected)
        adaptive = self.run_cli(review, 'new', 'one', 'claude', '--adaptive', '--pins', str(pins))
        self.assertLess(set(adaptive['plan']['reviewers']), set(expected))
        for platform, skill in [('claude', self.claude), ('codex', self.codex)]:
            review = skill/'scripts/review.py'
            gate = skill/'scripts/action.py'
            state = self.run_cli(review, 'new', 'one', platform, '--pins', str(pins))
            self.assertEqual(state['mode'], 'full')
            run = state['run']
            obligations = self.run_cli(review, 'suggest', run)
            self.assertEqual(self.run_cli(review, 'leads', run), [])
            self.assertEqual({r['role'] for r in obligations}, set(state['jobs']))
            self.run_cli(review, 'map', run, fail=True)
            state = self.run_cli(review, 'plan', run, stdin=obligations)
            for phase in ('independent', 'challenge'):
                while state['next']:
                    self.assertEqual(len(state['next']), 1)
                    role = state['next'][0]
                    state = self.report(review, run, role, 'test-event-'+role)
                if phase == 'independent':
                    self.assertEqual(state['phase'], 'barrier')
                    self.run_cli(review, 'announced', run)
                    checks = [dict(id=o['id'], status='verified', sources=['p1f1'], evidence='quota.py:1 zero check')
                              for o in obligations]
                    self.run_cli(review, 'coverage', run, stdin=checks)
                    state = self.run_cli(review, 'followup', run, 'material')
            self.assertEqual(state['jobs']['scout'], 'reported')
            evidence = self.home / 'evidence.json'
            finding = dict(id='F1', repo=key, number=9, path='quota.py', tree='head',
                           start=1, end=1, inline=True, raised_by=['detective', 'guardian'], quote='cap = limit or 7')
            packet = dict(revision=state['revision'], findings=[finding], checks=[])
            verify = [review, 'verify', run, '--pins', str(pins), '--evidence', str(evidence)]
            evidence.write_text(json.dumps(packet))
            self.assertIn('quotation', self.run_cli(*verify, fail=True))
            finding['quote'] = 'cap = limit or 5'
            evidence.write_text(json.dumps(packet))
            self.run_cli(*verify)
            ledger = self.state / 'runs' / (run + '.json')
            self.assertNotIn(finding['quote'], ledger.read_text())
            people = {name:dict(tool=platform, model='not exposed', reasoning='not exposed',
                                implementation='none') for name in ['chief', *state['jobs']]}
            calls = Path(self.env['FIXTURE']).with_suffix('.calls')
            before = calls.read_bytes()
            reservations = self.state/'runs/reservations.json'
            prior = reservations.read_bytes() if reservations.exists() else None
            assessment = dict(merge='conditional', eligibility='eligible', validation='sufficient',
                              findings={'F1': 'unresolved'}, rationale='The meaning of zero needs confirmation.',
                              conditions=['Confirm whether zero disables allocations.'])
            decision = dict(target=info['url'], head=head, assessment=assessment)
            self.assertEqual(self.run_cli(gate, 'recommend', run, stdin=decision)['event'], 'COMMENT')
            question = dict(decision, kind='publish', participants=people, comments=[],
                            summary='Should an explicit zero disable allocations?')
            draft = self.run_cli(gate, 'preview', run, stdin=question)
            self.assertEqual(draft['preview']['payload']['event'], 'COMMENT')
            self.assertTrue(draft['preview']['payload']['body'].startswith('@Writer\n\nShould'))
            decision['assessment'] = dict(assessment, merge='hold', findings={'F1': 'merge-blocker'},
                                          rationale='Zero must stay zero. The new fallback grants five.',
                                          conditions=['Preserve explicit zero and verify the null default.'])
            self.assertEqual(self.run_cli(gate, 'recommend', run, stdin=decision)['event'], 'REQUEST_CHANGES')
            summary = ('Please check two cases.\n\n1. Preserve zero quota.\n'
                       '   - Verify the display and the saved value.\n2. Keep the default for null.')
            plan = dict(decision, kind='publish',
                        participants=people, summary=summary, comments=[
                            dict(finding='F1', path='quota.py', line=2, side='RIGHT',
                                 body='A zero quota now falls back to five. Default only for None.')])
            self.run_cli(gate, 'preview', run, stdin=plan, fail=True)
            plan['comments'][0]['line'] = 1
            preview = self.run_cli(gate, 'preview', run, stdin=plan)
            self.assertEqual(preview['recommendation']['event'], 'REQUEST_CHANGES')
            self.assertEqual(preview['preview']['payload']['event'], 'REQUEST_CHANGES')
            body = preview['preview']['payload']['body']
            self.assertTrue(body.startswith('@Writer\n\n' + summary + '\n\nAI review with Git Gauntlet ('))
            comment, = preview['preview']['payload']['comments']
            self.assertEqual(set(comment), {'path', 'line', 'side', 'body'})
            self.assertEqual(comment['body'], plan['comments'][0]['body'] +
                             '\n\n*Raised by The Detective and The Guardian.*')
            self.assertIn(f'<summary>{len(people)} reviewers · Model not exposed</summary>', body)
            self.assertEqual(body.count('Reasoning effort not exposed'), 1)
            self.assertTrue(body.endswith('</details>'))
            self.run_cli(gate, 'claim', run, preview['fingerprint'], stdin=plan, fail=True)
            self.assertEqual(calls.read_bytes(), before)
            self.assertEqual(reservations.read_bytes() if reservations.exists() else None, prior)
            token = self.run_cli(gate, 'preview', run, stdin=plan)['fingerprint']
            pr['body'] = 'Changed acceptance criteria'
            host()
            self.run_cli(gate, 'claim', run, token, '--human-authorized', stdin=plan, fail=True)
            pr['body'] = 'Preserve behavior'
            host()
            token = self.run_cli(gate, 'preview', run, stdin=plan)['fingerprint']
            reservation = self.run_cli(gate, 'claim', run, token, '--human-authorized', stdin=plan)
            self.assertEqual(reservation['action']['payload']['body'], body)
            self.assertEqual(reservation['action']['payload']['comments'], [comment])
            self.assertEqual(reservation['action']['payload']['commit_id'], head)
            self.assertEqual(reservation['action']['payload']['event'], 'REQUEST_CHANGES')
            self.assertNotIn('assessment', reservation['action']['payload'])
            self.run_cli(review, 'forget', run, '--confirmed', fail=True)
            self.run_cli(gate, 'absent', run, reservation['reservation'], '--verified-outcome', stdin=plan)
            # Revisit the same PR through the other platform after a new commit.
            if platform == 'codex':
                (self.repo/'quota.py').write_text('cap = 5 if limit is None else limit\n# boundary retained\n')
                self.git('commit', '-qam', 'Restore zero')
                corrected = self.git('rev-parse', 'HEAD')
                pr['headRefOid'] = corrected
                pr['commits']['totalCount'] = 2
                pr['commits']['nodes'].append(dict(commit=dict(oid=corrected,
                    authors=dict(pageInfo=dict(hasNextPage=False), nodes=[dict(user=dict(login='other'))]))))
                host()
                pins.write_text(json.dumps(self.run_cli(pin, key, '9', str(self.repo), '--profile', 'one')))
                todo = self.run_cli(profile, 'one', 'scan', key, '--rev', corrected)['remaining']
                if todo:
                    self.run_cli(profile, 'one', 'assess', key,
                                 stdin=dict(rev=corrected, areas={k: areas[k] for k in todo}))
                other = self.claude / 'scripts/review.py'
                follow = self.claude / 'scripts/follow_up.py'
                current = self.run_cli(other, 'new', 'one', 'claude', '--adaptive', '--pins', str(pins))
                again = current['run']
                self.assertEqual(self.run_cli(follow, again)['latest'], run)
                delta = self.run_cli(follow, again, '--previous', run)
                self.assertEqual(delta[key]['paths'], ['quota.py'])
                self.run_cli(follow, again, '--prior', fail=True)
                selected = [o for o in obligations if o['role'] in current['jobs']]
                current = self.run_cli(other, 'plan', again, stdin=selected)
                while current['next']:
                    role = current['next'][0]
                    current = self.report(other, again, role, 'second-test-event-'+role)
                self.run_cli(other, 'announced', again)
                self.assertEqual(self.run_cli(follow, again, '--prior')[0]['id'], 'F1')
                self.run_cli(other, 'coverage', again, stdin=[
                    dict(id=o['id'], status='verified', sources=['p1f1'], evidence='quota.py:1 restored') for o in selected])
                current = self.run_cli(other, 'followup', again, 'material')
                while current['next']:
                    role = current['next'][0]
                    current = self.report(other, again, role, 'second-test-event-'+role)
                evidence.write_text(json.dumps(dict(revision=current['revision'], findings=[], checks=[])))
                verify = [other,'verify',again,'--pins',str(pins),'--evidence',str(evidence)]
                self.run_cli(*verify, fail=True)
                self.run_cli(follow, again, '--resolve', stdin=dict(F1=dict(
                    status='resolved', evidence='quota.py now preserves zero', verifier='resolved',
                    citation=dict(repo=key, number=9, tree='head', path='quota.py', start=1, end=1,
                                  quote='cap = 5 if limit is None else limit'))))
                self.assertEqual(self.run_cli(*verify)['phase'], 'verified')
                self.run_cli(self.claude/'scripts/action.py', 'claim', again, token,
                             '--human-authorized', stdin=plan, fail=True)
                # Closure permits a new recommendation, never reuse the previous event or consent.
                next_gate = self.claude/'scripts/action.py'
                decision = dict(target=info['url'], head=corrected, assessment=dict(
                    merge='merge', eligibility='eligible', validation='sufficient', findings={},
                    rationale='The cited guard now defaults only when the limit is null.', conditions=[]))
                before = calls.read_bytes()
                self.assertEqual(self.run_cli(next_gate, 'recommend', again, stdin=decision)['event'], 'APPROVE')
                reviewers = {name:dict(tool='claude', model='not exposed', reasoning='not exposed',
                                       implementation='none') for name in ['chief', *current['jobs']]}
                approval = dict(decision, kind='publish', participants=reviewers, comments=[],
                                summary='The corrected guard preserves explicit zero and defaults only for null.')
                shown = self.run_cli(next_gate, 'preview', again, stdin=approval)
                self.assertEqual(shown['recommendation']['event'], 'APPROVE')
                self.assertEqual(shown['preview']['payload']['event'], 'APPROVE')
                self.assertTrue(shown['preview']['payload']['body'].startswith('@Writer\n\nThe corrected guard'))
                self.assertEqual(shown['preview']['payload']['commit_id'], corrected)
                self.run_cli(next_gate, 'claim', again, shown['fingerprint'], stdin=approval, fail=True)
                self.assertEqual(calls.read_bytes(), before)
                self.run_cli(other, 'forget', again, '--confirmed')
            self.run_cli(review, 'forget', run, '--confirmed')
            self.assertEqual(set(calls.read_text().splitlines()), {'read'})
        self.assertEqual(self.git('status', '--porcelain'), '')

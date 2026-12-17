"""Cross-client exercise of private learning using local commits and a read-only host stub."""
import json
import unittest

if __package__:
    from . import test_installed
else:
    import test_installed


class LearningCLI(unittest.TestCase):
    def test_approved_lesson_only_reaches_target_reviewer_until_forgotten(self):
        fx = test_installed.Installed()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        pins, info, _, pr, host = fx.prepare_quota_review()
        repo = info['repo']
        codex, claude = fx.codex/'scripts', fx.claude/'scripts'

        # Review the broken revision as PR 8. PR 9 restores the explicit missing-value check.
        pr['number'] = 8
        host()
        pins.write_text(json.dumps(fx.run_cli(codex/'scope.py', repo, '8', str(fx.repo), '--profile', 'one')))
        (fx.repo/'quota.py').write_text('cap = 5 if limit is None else limit\n')
        fx.git('commit', '-qam', 'Restore zero')
        pr.update(number=9, state='MERGED', baseRefOid=info['head'], headRefOid=fx.git('rev-parse', 'HEAD'))
        host()

        rule = dict(id='quota-zero', version=1, status='active', title='Quota boundaries',
                    reviewers=['guardian'], match={'paths': ['quota.py']},
                    question='What happens when a caller supplies zero?',
                    exception='Zero can be explicitly rejected by the caller.')
        report = dict(kind='historical-defect', cause='coverage', fix=9, replay='passed', rule=rule,
                      trial='Zero failure detected and correct default defended.',
                      summary='Disabled accounts received five messages.',
                      evidence='The corrected revision preserves a zero quota.')

        def learn(client, *args, **options):
            return fx.run_cli(client/'learning.py', 'one', repo, *args, **options)

        profile = fx.state/'profiles/one.json'
        before = profile.read_bytes()
        token = learn(codex, 'preview', stdin=report)['fingerprint']
        save = ('save', '--fingerprint', token)
        learn(claude, *save, stdin=report, fail=True)
        learn(claude, *save, '--confirmed', stdin=dict(report, evidence='Revised evidence.'), fail=True)
        learn(claude, 'save', '--fingerprint', '0'*64, '--confirmed', stdin=report, fail=True)
        self.assertEqual(profile.read_bytes(), before)
        learn(claude, *save, '--confirmed', stdin=report)
        self.assertIn(rule['id'], json.dumps(learn(codex, 'list')))

        def plan(client, platform):
            cli = client/'review.py'
            run = fx.run_cli(cli, 'new', 'one', platform, '--pins', str(pins))['run']
            fx.run_cli(cli, 'plan', run, stdin=fx.run_cli(cli, 'suggest', run))
            return run

        run = plan(codex, 'codex')
        for role in ('guardian', 'detective'):
            brief = fx.run_cli(claude/'review.py', 'brief', run, role)
            expected = [rule['question']] if role == 'guardian' else []
            self.assertEqual(brief.get('questions', []), expected)
            for hidden in (report['summary'], report['evidence'], rule['title'], rule['exception']):
                self.assertNotIn(hidden, json.dumps(brief))

        learn(codex, 'forget', rule['id'], fail=True)
        self.assertIn(rule['id'], json.dumps(learn(claude, 'list')))
        learn(codex, 'forget', rule['id'], '--confirmed')
        self.assertNotIn(rule['id'], json.dumps(learn(claude, 'list')))
        later = plan(claude, 'claude')
        self.assertNotIn(rule['question'], json.dumps(fx.run_cli(codex/'review.py', 'brief', later, 'guardian')))

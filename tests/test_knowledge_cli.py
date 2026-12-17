"""Exercise selective shared guidance from an independently pinned, local Git source."""
import json
import unittest

if __package__:
    from . import test_installed
else:
    import test_installed


class KnowledgeCLI(unittest.TestCase):
    def test_cross_client_approval_selects_only_the_authorized_revision_scope_and_role(self):
        fx = test_installed.Installed()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        pins, info, *_ = fx.prepare_quota_review()
        codex, claude = fx.codex/'scripts', fx.claude/'scripts'
        source = fx.home/'shared handbook'
        manifest = source/'review-knowledge/manifest.json'
        manifest.parent.mkdir(parents=True)

        def git(*args):
            return fx.git('-C', str(source), *args)

        def knowledge(client, *args, **opts):
            return fx.run_cli(client/'knowledge.py', 'one', info['repo'], *args, **opts)

        def plan(client, platform):
            cli = client/'review.py'
            state = fx.run_cli(cli, 'new', 'one', platform, '--pins', str(pins))
            run = state['run']
            fx.run_cli(cli, 'plan', run, stdin=fx.run_cli(cli, 'suggest', run))
            return run, state['plan'].get('guidance', [])

        git('init', '-q')
        git('config', 'user.name', 'Fixture')
        git('config', 'user.email', 'fixture@example.invalid')
        git('remote', 'add', 'origin', 'https://github.com/fixture-a/handbook.git')
        rule = dict(id='quota-zero', version=1, status='active', title='Quota boundaries',
                    reviewers=['guardian'], match={'paths': ['quota.py']},
                    question='What happens when a caller supplies zero?',
                    exception='Zero can be explicitly rejected by the caller.')
        other = dict(rule, id='fee-zero', question='What counts as a fee waiver?')

        def write(item):
            manifest.write_text(json.dumps(dict(schema=1, rules=[
                dict(scope='organization', rule=item), dict(scope='domain', domain='fees', rule=other)])))

        write(rule)
        git('add', 'review-knowledge')
        git('commit', '-qm', 'Initial guidance')
        trusted = git('rev-parse', 'HEAD')
        connect = ('connect', 'handbook', '--origin', 'fixture-a/handbook',
                   '--path', str(source), '--level', 'organization', '--commit')
        profile = fx.state/'profiles/one.json'
        before = profile.read_bytes()
        token = knowledge(codex, *connect, trusted)['fingerprint']
        write(dict(rule, version=2, question='How are limits rounded?'))
        git('commit', '-qam', 'Newer guidance')
        accept = ('--confirmed', '--fingerprint', token)
        knowledge(claude, *connect, git('rev-parse', 'HEAD'), *accept, fail=True)
        self.assertEqual(profile.read_bytes(), before)
        knowledge(claude, *connect, trusted, *accept)
        self.assertIn('handbook', json.dumps(knowledge(codex, 'list')))

        write(dict(rule, version=3, question='What happens to uncommitted changes?'))
        run, guidance = plan(codex, 'codex')
        self.assertEqual([(ref['source'], ref['commit'], ref['id']) for ref in guidance],
                         [('handbook', trusted, rule['id'])])
        for role in ('guardian', 'detective'):
            brief = fx.run_cli(claude/'review.py', 'brief', run, role)
            self.assertEqual(brief['questions'], [rule['question']] if role == 'guardian' else [])
            for hidden in (str(source), trusted, rule['title'], rule['exception'], other['question']):
                self.assertNotIn(hidden, json.dumps(brief))

        knowledge(codex, 'disconnect', 'handbook', fail=True)
        knowledge(claude, 'disconnect', 'handbook', '--confirmed')
        fx.run_cli(codex/'review.py', 'brief', run, 'guardian', fail=True)
        later, guidance = plan(claude, 'claude')
        self.assertEqual(guidance, [])
        self.assertEqual(fx.run_cli(codex/'review.py', 'brief', later, 'guardian')['questions'], [])

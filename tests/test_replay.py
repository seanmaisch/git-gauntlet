"""Run disconnected historical comparisons through both installed entry points."""
import json
import unittest

if __package__:
    from . import test_installed
else:
    import test_installed


def read(path):
    return json.loads(path.read_text())


def put(path, data):
    path.write_text(json.dumps(data))


class Replay(unittest.TestCase):
    def setUp(self):
        self.fx = fx = test_installed.Installed()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        _, self.pin, _, _, _ = fx.prepare_quota_review()
        self.root = fx.home / 'replay'
        self.repo = self.pin['repo']
        self.profile = fx.state / 'profiles/one.json'
        profile = read(self.profile)
        rule = dict(id='zero', version=1, status='proposed', title='Limits', reviewers=['guardian'],
                    match=dict(paths=['quota.py']), question='How are missing and zero values distinguished?',
                    exception='An earlier guard can reject zero.')
        profile['repos'][self.repo]['learning'] = {
            'zero': dict(rule=rule, pins={'original': self.pin}, replay='unavailable')}
        put(self.profile, profile)
        self.original = self.profile.read_bytes()

        def commit(text):
            (fx.repo/'quota.py').write_text(text+'\n')
            fx.git('commit', '-qam', 'Later change')
            return fx.git('rev-parse', 'HEAD')

        control = commit('cap = limit if limit is not None else 5')
        transfer = commit('cap = int(limit or 10)')
        commit('hidden_later_fix = True')
        def case(kind, outcome, head, criterion):
            return dict(scenario=kind, expected=outcome, base=self.pin['base'], head=head,
                        files=['quota.py'], requirement='A caller can specify zero.', criterion=criterion)

        self.config = dict(previous='2.4.0', platforms=['codex', 'claude'], repeat=1,
                           source='personal', rule='zero', cases=[
                               case('historical', 'defect', self.pin['head'], 'Zero becomes five.'),
                               case('control', 'clean', control, 'Zero remains zero.'),
                               case('transfer', 'defect', transfer, 'Zero becomes ten.')])

    def cli(self, op, *args, fail=False, client='codex'):
        return self.fx.run_cli(getattr(self.fx, client)/'scripts/replay.py', 'one', self.repo, op,
                               str(self.root), *args, fail=fail,
                               stdin=self.config if op in ('preview','prepare') else None)

    def prepare(self):
        token = self.cli('preview')['fingerprint']
        result = self.cli('prepare', '--fingerprint', token, '--confirmed', client='claude')
        self.assertEqual(result['trials'], 18)
        self.assertEqual(self.root.stat().st_mode & 0o077, 0)
        self.plan = read(self.root/'plan.json')['data']
        self.responses = {}
        for key, r in self.plan['trials'].items():
            case = self.config['cases'][r['index']]
            task = read(self.root/'tasks'/(key+'.json'))
            self.assertEqual(task['task_id'], key)
            self.assertEqual('question' in task, r['arm'] == 'guided')
            for hidden in ('hidden_later_fix', self.pin['head'], self.repo, 'criterion',
                           case['criterion'], 'platform', 'historical', 'guided', '2.4.0'):
                self.assertNotIn(hidden, json.dumps(task))
            hit = r['arm'] == 'guided' and case['expected'] == 'defect'
            response = dict(task_id=key, answer='Zero replaced' if hit else 'No issue',
                            usage=dict(elapsed_seconds=2, tokens=20, cost_usd=None))
            self.responses[key] = response
            put(self.root/'responses'/(key+'.json'), response)

    def test_score_both_clients_without_exposing_arms_or_mutating_lesson(self):
        self.prepare()
        self.assertEqual(self.cli('blind')['packets'], 18)
        self.cli('report', fail=True)
        for packet in (self.root/'blind').iterdir():
            row = read(packet)
            self.assertEqual(set(row), {'id','answer','expected','criterion','requirement'})
            self.assertNotIn(row['id'], self.responses)
            hit = row['answer'] == 'Zero replaced'
            put(self.root/'grades'/packet.name, dict(id=row['id'], grade=dict(
                detected=hit, examined=True, actionable=hit, override=False, false_positives=0,
                duplicates=0, adjudication_seconds=3)))
        report = self.cli('report', client='claude')
        for client in ('claude', 'codex'):
            results = report['results'][client]
            self.assertEqual(results['arms']['guided']['totals']['recall'], 1)
            self.assertEqual(results['arms']['current']['totals']['historical_misses'], 1)
            self.assertEqual(results['guided_minus_current']['totals']['detected'], 2)
            self.assertIsNone(results['guided_minus_current']['totals']['cost_usd'])
        self.assertEqual(self.original, self.profile.read_bytes())

    def test_approval_binds_files_questions_and_location(self):
        token = self.cli('preview')['fingerprint']
        self.cli('prepare', '--fingerprint', token, fail=True)
        self.config['cases'][1]['requirement'] = 'Respect quotas.'
        self.cli('prepare', '--fingerprint', token, '--confirmed', fail=True)
        self.assertFalse(self.root.exists())
        self.root = self.fx.repo/'private'
        self.cli('preview', fail=True)
        self.root = self.fx.claude/'private'
        self.cli('preview', fail=True)
        self.root = self.fx.state/'private'
        self.cli('preview', fail=True)

    def test_reject_invented_history_duplicate_cases_and_unblinded_requirements(self):
        h, c, t = self.config['cases']
        old = h['head']
        h['head'] = self.fx.git('rev-parse', 'HEAD')
        self.cli('preview', fail=True)
        h['head'] = old
        t['head'] = c['head']
        self.cli('preview', fail=True)
        t['head'] = self.fx.git('rev-parse', 'HEAD^')
        c['requirement'] = 'Read commit ' + old
        self.cli('preview', fail=True)

    def test_oversize_escaped_text_rejected_before_export(self):
        fx = self.fx
        for name in ('large1.py', 'large2.py'):
            (fx.repo/name).write_text('\t' * 65536)
            fx.git('add', name)
        fx.git('commit', '-qm', 'Large escaped example')
        self.config['cases'][2].update(head=fx.git('rev-parse', 'HEAD'), files=['large1.py','large2.py'])
        self.assertIn('Packet too large', self.cli('preview', fail=True))
        self.assertFalse(self.root.exists())

    def test_reject_changed_tampered_or_missing_inputs(self):
        self.prepare()
        key, answer = next(iter(self.responses.items()))
        path = self.root/'responses'/(key+'.json')
        path.unlink()
        self.cli('blind', fail=True)
        for text in ('My task was '+key, 'Claude Code found an issue.', 'Token: private'):
            put(path, dict(answer, answer=text))
            self.cli('blind', fail=True)
            self.assertFalse((self.root/'blind').exists())
        put(path, answer)
        self.cli('blind')
        put(path, dict(answer, answer='Changed'))
        for packet in (self.root/'blind').iterdir():
            put(self.root/'grades'/packet.name, dict(id=packet.stem, grade={}))
        self.assertIn('Changed response', self.cli('report', fail=True))
        self.cli('blind', fail=True)
        put(self.root/'tasks'/path.name, dict(task_id=key))
        self.assertIn('Task changed', self.cli('report', fail=True))

    def test_reject_different_workspace_or_rule_after_preparation(self):
        self.prepare()
        profile = read(self.profile)
        profile['salt'] = 'other'
        put(self.profile, profile)
        self.cli('blind', fail=True)
        profile = json.loads(self.original)
        profile['repos'][self.repo]['learning']['zero']['rule']['version'] = 2
        put(self.profile, profile)
        self.assertIn('Lesson or authorization changed', self.cli('blind', fail=True))

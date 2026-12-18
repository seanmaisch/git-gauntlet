"""Check help as installed on both clients, with no workspace or GitHub access."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLIENTS = {'codex': ('.agents', '$'), 'claude': ('.claude', '/')}
COMMAND = re.compile(r'`([$/])git-gauntlet ([^`\n]+)`')


def commands(text, prefix):
    return {name for p, name in COMMAND.findall(text) if p == prefix}


class Help(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.home = home = Path(tmp.name).resolve()
        cls.cwd = home / 'empty work folder'
        cls.cwd.mkdir()
        # A broken private data root and an import trap must have no effect.
        trap = home / 'unavailable'
        trap.write_text('private sentinel')
        (cls.cwd/'sitecustomize.py').write_text('raise SystemExit(43)')
        cls.env = dict(HOME=str(home), PATH='', GIT_GAUNTLET_HOME=str(trap), PYTHONPATH=str(cls.cwd))
        subprocess.run([sys.executable, '-I', '-S', '-B', str(ROOT/'install.py'), 'both'],
                       check=True, cwd=cls.cwd, env=cls.env, capture_output=True)
        cls.roots = {c: home/folder/'skills/git-gauntlet' for c, (folder, _) in CLIENTS.items()}

    def call(self, client, *args, fail=False):
        script = self.roots[client]/'scripts/help.py'
        result = subprocess.run([sys.executable, '-I', '-S', '-B', str(script), client, *args],
                                cwd=self.cwd, env=self.env, text=True, capture_output=True, timeout=10)
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn('Traceback', result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_menu_matches_both_documented_command_columns(self):
        guide = (ROOT/'README.md').read_text().split('## Command guide\n')[1].split('### ')[0]
        for client, (_, prefix) in CLIENTS.items():
            output = self.call(client, 'help')
            listed = [line for line in output.splitlines() if line.startswith('- ')]
            menu = commands('\n'.join(listed), prefix)
            self.assertEqual(len(menu), len(listed))
            self.assertTrue(all('**' in line for line in listed))
            documented = commands(guide, prefix)
            # The guide shows the empty invocation separately from its optional topic.
            self.assertIn('help', documented)
            self.assertEqual(documented - {'help'}, menu)
            self.assertFalse(commands(output, '/' if prefix == '$' else '$'))

    def test_entry_points_and_public_invocations_have_help(self):
        guide = (ROOT/'README.md').read_text().split('## Command guide\n')[1].split('### ')[0]
        catalog = commands(guide, '$')
        for client, (_, prefix) in CLIENTS.items():
            entry = (self.roots[client]/'SKILL.md').read_text()
            for name in commands(entry, prefix):
                self.assertIn(name.removesuffix(' ...'), catalog)
            if client == 'claude':
                hint = next(line for line in entry.splitlines() if line.startswith('argument-hint:'))
                options = re.sub(r' <PR URL> \.\.\.| \[topic\]|[\[\]"]', '', hint.split(': ', 1)[1])
                for option in options.split(' | '):
                    self.assertTrue(any(c == option or c.startswith(option + ' ') for c in catalog), option)
        # Catch newly advertised commands even when a contributor omits the guide row.
        for doc in [ROOT/'README.md', *ROOT.glob('docs/*.md'), *ROOT.glob('shared/references/**/*.md')]:
            for _, name in COMMAND.findall(doc.read_text()):
                if name.startswith('help ') or name in ('-h', '--help'):
                    continue
                self.assertIn(re.sub(r' (?:-h|--help)$', '', name), catalog, doc.name)

    def test_general_aliases_and_installed_version(self):
        for client in CLIENTS:
            expected = 'Git Gauntlet ' + (ROOT/'VERSION').read_text().strip()
            self.assertEqual(self.call(client, 'version'), expected)
            self.assertEqual(self.call(client, '--version'), expected)
            overview = self.call(client, 'help')
            self.assertIn(expected, overview)
            for flag in ('-h', '--help'):
                self.assertEqual(self.call(client, flag), overview)

    def test_focused_topics_and_examples(self):
        for client, (_, prefix) in CLIENTS.items():
            for topic, example in [('review','full <PR URL>'), ('learn','learn <fix URL> --original <URL>'),
                                   ('profile','refresh profile workspace-slug'), ('knowledge','knowledge audit'),
                                   ('replay','replay')]:
                page = self.call(client, 'help', topic)
                self.assertIn(prefix+'git-gauntlet '+example, page)
                self.assertEqual(page.count('\n## '), 1)
                self.assertIn(prefix+'git-gauntlet help`', page)
                self.assertIn('approval' if topic in ('knowledge','learn','replay') else 'private', page.lower())

    def test_specific_commands_map_to_their_topic(self):
        for client in CLIENTS:
            for name, topic in [('follow-up','review'), ('full','review'), ('feedback','learn'),
                                ('setup','profile'), ('refresh profile','profile'),
                                ('profile context','profile'), ('context','profile'),
                                ('knowledge connect','knowledge'), ('knowledge audit','knowledge')]:
                expected = self.call(client, 'help', topic)
                self.assertEqual(self.call(client, '-h', *name.split()), expected)
                self.assertEqual(self.call(client, *name.split(), '--help'), expected)

    def test_unknown_topics_are_inert_and_never_echo_private_input(self):
        def tree():
            return {f: f.read_bytes() if f.is_file() else None for f in self.home.rglob('*')}
        before = tree()
        for client, (_, prefix) in CLIENTS.items():
            output = self.call(client, 'help', '../../unavailable', '$(touch marker)')
            self.assertIn('Unknown help topic', output)
            self.assertIn(prefix+'git-gauntlet help [topic]', output)
            self.assertNotIn('marker', output)
            self.assertNotIn('private sentinel', output)
        self.assertEqual(tree(), before)

    def test_do_not_follow_links_outside_the_installation(self):
        for client, root in self.roots.items():
            for command, file in [('version', root/'VERSION'), ('help', root/'references/help.md')]:
                original = file.read_bytes()
                file.unlink()
                try:
                    file.symlink_to(self.home/'unavailable')
                    self.call(client, command, fail=True)
                finally:
                    file.unlink(missing_ok=True)
                    file.write_bytes(original)

    def test_version_is_local_even_if_help_is_unavailable(self):
        for client, root in self.roots.items():
            version, ref = root/'VERSION', root/'references/help.md'
            original, guide = version.read_bytes(), ref.read_bytes()
            try:
                version.write_text('2.99.7\n')
                ref.unlink()
                self.assertEqual(self.call(client, 'version'), 'Git Gauntlet 2.99.7')
                self.call(client, 'help', fail=True)
                version.write_text('unavailable')
                self.call(client, 'version', fail=True)
            finally:
                version.write_bytes(original)
                ref.write_bytes(guide)

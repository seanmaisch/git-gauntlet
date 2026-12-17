"""Git Gauntlet upgrades from both 1.x releases in disposable homes."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

INSTALLER = Path(__file__).resolve().parents[1] / "install.py"
spec = importlib.util.spec_from_file_location("gauntlet_installer", INSTALLER)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name).resolve()

    def legacy(self, platform="codex", name="independent-review"):
        version = {"independent-review": "1.0.0", "code-council": "1.1.0"}[name]
        old = self.home / installer.PLATFORMS[platform] / "skills" / name
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        (old / "VERSION").write_text(version + "\n")
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in old.iterdir()}
        (old / ".installation.json").write_text(json.dumps(dict(
            package=old.name, platform=platform, version=version, files=files)))
        return old

    def cli(self, *args, fails=False):
        proc = subprocess.run([sys.executable, "-B", str(INSTALLER), *args], cwd=self.home,
                              text=True, capture_output=True,
                              env={"PATH": os.environ["PATH"], "HOME": str(self.home)})
        self.assertEqual(proc.returncode, 2 if fails else 0, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stderr

    def test_old_paths_are_replaced_only_on_explicit_update(self):
        old = [self.legacy(platform) for platform in ("codex", "claude")]
        profile = self.home / ".local/share/independent-review/profiles/sample.json"
        profile.parent.mkdir(parents=True)
        profile.write_bytes(b'{"schema": 1}')
        self.assertIn("--update", self.cli("both", fails=True))
        self.assertTrue(all(path.exists() for path in old))
        self.cli("both", "--update")
        for path in old:
            self.assertFalse(path.exists())
            current = path.with_name("git-gauntlet")
            marker = json.loads((current / ".installation.json").read_text())
            self.assertEqual(marker["package"], current.name)
            self.assertEqual(marker["files"], installer.tracked(current))
            self.assertEqual(marker["version"], (INSTALLER.parent / "VERSION").read_text().strip())
        self.assertEqual(profile.read_bytes(), b'{"schema": 1}')
        self.assertFalse((profile.parents[2] / "git-gauntlet").exists())

    def test_update_code_council_preserves_runs_profiles_and_reservations(self):
        old = [self.legacy(platform, "code-council") for platform in ("codex", "claude")]
        state = self.home / ".local/share/code-council"
        for rel in ("profiles/sample.json", "runs/reservations.json", "runs/old.json"):
            path = state / rel
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"preserve verbatim")
        before = installer.tracked(state)
        self.cli("both", "--update")
        for prior in old:
            self.assertFalse(prior.exists())
            current = prior.with_name("git-gauntlet")
            self.assertIn("name: git-gauntlet", (current / "SKILL.md").read_text())
            self.assertEqual((current / "VERSION").read_text().strip(), (INSTALLER.parent / "VERSION").read_text().strip())
        self.assertEqual(installer.tracked(state), before)
        self.assertFalse(state.with_name("git-gauntlet").exists())

    def test_older_managed_version_updates_both_clients_without_touching_profiles(self):
        self.cli("both")
        profile = self.home / ".local/share/git-gauntlet/profiles/one.json"
        profile.parent.mkdir(parents=True)
        profile.write_bytes(b"private")
        for base in installer.PLATFORMS.values():
            old = self.home / base / "skills/git-gauntlet"
            marker = old / ".installation.json"
            (old / "VERSION").write_text("2.0.0\n")
            marker.write_text(json.dumps(dict(json.loads(marker.read_text()),
                                              version="2.0.0", files=installer.tracked(old))))
        self.cli("both", "--update")
        for base in installer.PLATFORMS.values():
            installed = self.home / base / "skills/git-gauntlet/VERSION"
            self.assertEqual(installed.read_bytes(), (INSTALLER.parent / "VERSION").read_bytes())
        self.assertEqual(profile.read_bytes(), b"private")

    def test_patch_upgrade_is_numeric_and_refuses_downgrades(self):
        with patch.object(installer, "ROOT", self.home):
            (self.home / "VERSION").write_text("2.1.10")
            self.assertTrue(installer.supported_version(installer.NAME, "2.1.9"))
            for unknown in ("1.1.0", "2.01.0", "2.1", "2.1.10-beta", "2.1.11", "2.2.0", "3.0.0", None):
                self.assertFalse(installer.supported_version(installer.NAME, unknown))

    def test_preflight_of_both_protects_first_install_from_second_conflict(self):
        first = self.legacy("codex")
        second = self.legacy("claude")
        (second / "SKILL.md").write_text("Preserve my changes")
        self.assertIn("Local edits", self.cli("both", "--update", fails=True))
        self.assertTrue(first.is_dir())
        self.assertEqual((second / "SKILL.md").read_text(), "Preserve my changes")
        self.assertFalse(first.with_name("git-gauntlet").exists())

    def test_unmanaged_and_ambiguous_directories_are_left_alone(self):
        old = self.legacy()
        (old / ".installation.json").unlink()
        self.assertIn("Unmanaged", self.cli("codex", "--update", fails=True))
        current = old.with_name("git-gauntlet")
        current.mkdir()
        self.assertIn("Multiple skill names", self.cli("codex", "--update", fails=True))
        self.assertTrue(old.is_dir() and current.is_dir())

    def test_symlinks_and_foreign_markers_cannot_authorize_replacement(self):
        old = self.legacy()
        marker = old / ".installation.json"
        data = json.loads(marker.read_text())
        for key, value in (("platform", "claude"), ("package", "other"), ("version", "0.9")):
            marker.write_text(json.dumps({**data, key: value}))
            self.assertIn("Unrecognized", self.cli("codex", "--update", fails=True))
        marker.write_text(json.dumps(data))
        (old / "alias").symlink_to(old / "VERSION")
        self.assertIn("Symlink", self.cli("codex", "--update", fails=True))
        old.with_name("git-gauntlet").symlink_to(old, target_is_directory=True)
        self.assertIn("symlink", self.cli("codex", "--update", fails=True))
        self.assertTrue(marker.is_file())

    def test_failed_swap_restores_original_name_and_files(self):
        old = self.legacy()
        before = {p.name: p.read_bytes() for p in old.iterdir()}
        rename = Path.rename

        def fail_publish(path, target):
            if path.name == "new":
                raise OSError("synthetic rename failure")
            return rename(path, target)

        with patch.object(Path, "rename", fail_publish), self.assertRaisesRegex(OSError, "synthetic"):
            installer.install("codex", self.home, update=True)
        self.assertEqual(before, {p.name: p.read_bytes() for p in old.iterdir()})
        self.assertEqual(list(old.parent.iterdir()), [old])

    def test_failure_on_second_client_restores_both(self):
        prior = [self.legacy("codex", "code-council"), self.legacy("claude")]
        before = {old: installer.tracked(old) for old in prior}
        rename = Path.rename

        def fail_second_publish(path, target):
            if path.name == "new" and ".claude" in path.parts:
                raise OSError("second target interrupted")
            return rename(path, target)

        with patch.object(Path, "rename", fail_second_publish), self.assertRaisesRegex(OSError, "second"):
            installer.install("both", self.home, update=True)
        for old in prior:
            self.assertEqual(list(old.parent.iterdir()), [old])
            self.assertEqual(installer.tracked(old), before[old])

    def test_explicit_coexistence_excludes_legacy_names_even_on_updates(self):
        prior = self.legacy("claude", "code-council")
        (prior / ".installation.json").unlink()
        (prior / "SKILL.md").write_text("unrelated skill")
        alias = prior.with_name("independent-review")
        alias.symlink_to(prior)
        self.cli("claude", "--keep-legacy")
        self.cli("claude", "--update", "--keep-legacy")
        self.assertEqual((prior / "SKILL.md").read_text(), "unrelated skill")
        self.assertTrue(alias.is_symlink())
        target = prior.with_name("git-gauntlet")
        (target / "SKILL.md").write_text("local edit")
        self.assertIn("Local edits", self.cli("claude", "--update", "--keep-legacy", fails=True))
        self.assertEqual((target / "SKILL.md").read_text(), "local edit")

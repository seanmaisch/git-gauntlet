"""Exercise license distribution and update safety in disposable installations."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class LicenseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "home"
        self.home.mkdir()
        self.clients = {client: self.home / folder / "skills/git-gauntlet"
                        for client, folder in (("codex", ".agents"), ("claude", ".claude"))}

    def install(self, *args, source=ROOT, fails=False):
        result = subprocess.run(
            [sys.executable, "-B", str(source / "install.py"), "both", *args],
            cwd=self.home, env={"HOME": str(self.home)}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2 if fails else 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def snapshot(self):
        return {p.relative_to(self.home): p.read_bytes() if p.is_file() else None
                for p in self.home.rglob("*")}

    def prior_install(self):
        for client, root in self.clients.items():
            root.mkdir(parents=True)
            (root / "SKILL.md").write_text("Previous managed entry\n")
            (root / "VERSION").write_text("2.5.1\n")
            files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()}
            (root / ".installation.json").write_text(json.dumps(dict(
                package=root.name, platform=client, version="2.5.1", files=files)))

    def check_licenses(self):
        original = (ROOT / "LICENSE").read_bytes()
        self.assertTrue(original.startswith(b"MIT License\n"))
        for root in self.clients.values():
            license_path = root / "LICENSE"
            self.assertFalse(license_path.is_symlink())
            self.assertEqual(license_path.read_bytes(), original)
            marker = json.loads((root / ".installation.json").read_text())
            self.assertEqual(marker["files"]["LICENSE"], hashlib.sha256(original).hexdigest())
            self.assertEqual(marker["version"], (ROOT / "VERSION").read_text().strip())

    def test_exact_license_tracked_on_both_clients(self):
        self.install()
        self.check_licenses()

    def test_upgrade_adds_license_to_older_managed_installations(self):
        self.prior_install()
        self.install("--update")
        self.check_licenses()

    def test_edited_license_preserved_on_both_client_update(self):
        self.install()
        self.check_licenses()
        (self.clients["claude"] / "LICENSE").write_text("Local edit\n")
        before = self.snapshot()
        self.install("--update", fails=True)
        self.assertEqual(self.snapshot(), before)

    def reject_source(self, change):
        self.prior_install()
        source = self.home.parent / "release"
        source.mkdir()
        for name in ("install.py", "VERSION", "LICENSE", "MANIFEST.sha256", "README.md"):
            shutil.copyfile(ROOT / name, source / name)
        for name in ("shared", "platforms"):
            shutil.copytree(ROOT / name, source / name)
        license_path = source / "LICENSE"
        license_path.unlink()
        change(license_path)
        before = self.snapshot()
        self.install("--update", source=source, fails=True)
        self.assertEqual(self.snapshot(), before)

    def test_tampered_source_rejected(self):
        self.reject_source(lambda p: p.write_bytes((ROOT / "LICENSE").read_bytes() + b"Altered\n"))

    def test_missing_source_rejected(self):
        self.reject_source(lambda p: None)

    def test_link_to_identical_license_rejected(self):
        self.reject_source(lambda p: p.symlink_to(ROOT / "LICENSE"))

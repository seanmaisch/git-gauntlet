#!/usr/bin/env python3
"""Install Git Gauntlet locally. Never open a profile or contact a service."""
import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
NAME = "git-gauntlet"
LEGACY = {"code-council": "1.1.0", "independent-review": "1.0.0"}
MARKER = ".installation.json"
PLATFORMS = {"codex": ".agents", "claude": ".claude"}


def tracked(root):
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlink refused: {path}")
        if path.is_dir() or path == root / MARKER:
            continue
        if not path.is_file():
            raise ValueError(f"Unexpected file: {path}")
        if path.parent.name == "__pycache__" and path.suffix == ".pyc":
            continue
        result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def verify_release():
    """Check the release and return the exact license bytes for both clients."""
    license_path = ROOT / "LICENSE"
    if license_path.is_symlink() or not license_path.is_file():
        raise ValueError("Expected a regular LICENSE file. Re-extract a trusted copy")
    license_text = license_path.read_bytes()
    manifest = ROOT / "MANIFEST.sha256"
    if not manifest.exists():
        return license_text  # Also support the original source checkout.
    expected = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        sha, rel = line.split("  ", 1)
        if rel in expected or not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
            raise ValueError("Invalid manifest")
        expected[rel] = sha
    actual = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
              for name in ("VERSION", "install.py")}
    actual["LICENSE"] = hashlib.sha256(license_text).hexdigest()
    for name in ("platforms", "shared"):
        directory = ROOT / name
        if directory.is_symlink():
            raise ValueError("Invalid package directory")
        actual.update({f"{name}/{rel}": sha for rel, sha in tracked(directory).items()})
    if actual != {name: sha for name, sha in expected.items()
                  if name in ("VERSION", "install.py", "LICENSE") or name.startswith(("platforms/", "shared/"))}:
        raise ValueError("Release payload differs from the manifest. Re-extract a trusted copy")
    return license_text


def supported_version(name, installed):
    if name != NAME:
        return installed == LEGACY[name]
    # Managed stable releases within this major version, including a same-version repair.
    def parse(value):
        if isinstance(value, str) and re.fullmatch(r"2\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", value):
            return tuple(map(int, value.split(".")))
    old, incoming = parse(installed), parse((ROOT / "VERSION").read_text().strip())
    return old is not None and incoming is not None and old <= incoming


def preflight(platform, home, update, keep_legacy=False):
    """Identify one managed installation to replace, or a vacant destination."""
    parent = home / PLATFORMS[platform] / "skills"
    targets = [parent / NAME]
    if not keep_legacy:
        targets.extend(parent / name for name in LEGACY)
    for path in (parent.parent, parent, *targets):
        if path.is_symlink():
            raise ValueError(f"Refusing to install through a symlink at {path}")
    found = [path for path in targets if path.exists()]
    if len(found) > 1:
        raise ValueError(f"Multiple skill names exist in {parent}. Preserve and move one aside first")
    if not found:
        return None
    current = found[0]
    if not update:
        raise ValueError(f"{current} exists. Use --update to replace a managed installation")
    marker = current / MARKER
    if marker.is_symlink() or not marker.is_file():
        raise ValueError(f"Unmanaged install at {current}. Move it aside first")
    prior = json.loads(marker.read_text(encoding="utf-8"))
    if (not isinstance(prior, dict) or prior.get("package") != current.name
            or prior.get("platform") != platform
            or not supported_version(current.name, prior.get("version"))):
        raise ValueError(f"Unrecognized installation at {current}. Move it aside first")
    files = tracked(current)
    if (not {"SKILL.md", "VERSION"} <= files.keys() or prior.get("files") != files
            or (current / "VERSION").read_text().strip() != prior.get("version")):
        raise ValueError(f"Local edits or unknown files at {current}. Preserve them first")
    return current


@contextmanager
def swap(platform, home, update, current, keep_legacy, license_text):
    """Keep the old tree until all selected clients have installed successfully."""
    parent = home / PLATFORMS[platform] / "skills"
    dest = parent / NAME
    version = (ROOT / "VERSION").read_text().strip()
    parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    temp = Path(tempfile.mkdtemp(prefix=".git-gauntlet-install-", dir=parent))
    staged, backup = temp / "new", temp / "previous"
    try:
        staged.mkdir()
        for source in (ROOT / "shared", ROOT / "platforms" / platform):
            for rel in tracked(source):
                if Path(rel).suffix not in {".md", ".py", ".yaml"}:
                    raise ValueError(f"Unexpected package path {rel}")
                target = staged / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / rel, target)
        shutil.copyfile(ROOT / "VERSION", staged / "VERSION")
        (staged / "LICENSE").write_bytes(license_text)
        if not (staged / "SKILL.md").is_file():
            raise ValueError("Missing entry point")
        files = tracked(staged)
        marker = json.dumps(dict(package=NAME, platform=platform, version=version, files=files))
        (staged / MARKER).write_text(marker)
        if preflight(platform, home, update, keep_legacy) != current:
            raise ValueError("Installation changed during staging. Inspect before retrying")
        if current is not None:
            current.rename(backup)
        try:
            staged.rename(dest)
            try:
                yield
            except BaseException:
                if (dest.is_symlink() or (dest / MARKER).is_symlink()
                        or tracked(dest) != files or (dest / MARKER).read_text() != marker):
                    raise ValueError(f"Files changed during installation. Inspect {dest}")
                dest.rename(staged)
                raise
        except BaseException:
            if backup.exists() and not current.exists() and not current.is_symlink():
                backup.rename(current)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    finally:
        if not backup.exists():
            shutil.rmtree(temp)
        else:
            print(f"Previous installation preserved at {backup}", file=sys.stderr)


def install(target, home, update=False, keep_legacy=False):
    license_text = verify_release()
    targets = list(PLATFORMS) if target == "both" else [target]
    prior = {p: preflight(p, home, update, keep_legacy) for p in targets}
    with ExitStack() as transaction:
        for platform in targets:
            transaction.enter_context(swap(platform, home, update, prior[platform], keep_legacy, license_text))
    version = (ROOT / "VERSION").read_text().strip()
    for platform in targets:
        dest = home / PLATFORMS[platform] / "skills" / NAME
        print(f"Git Gauntlet {version} for {platform} installed at {dest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=["codex", "claude", "both"])
    parser.add_argument("--update", action="store_true",
                        help="replace unmodified managed Git Gauntlet, Code Council 1.1.0 or independent-review 1.0.0")
    parser.add_argument("--keep-legacy", action="store_true",
                        help="leave all code-council and independent-review installs untouched")
    parser.add_argument("--home", type=Path, default=Path.home(), help="alternative home for staging or tests")
    args = parser.parse_args()
    if os.name != "posix" or sys.version_info < (3, 10):
        parser.error("Requires macOS or Linux and Python 3.10+")
    try:
        home = args.home.expanduser().resolve()
        install(args.target, home, args.update, args.keep_legacy)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

"""Select Git Gauntlet reviewers. No file, network or profile reads."""
import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import PurePosixPath

CORE = ("advocate", "detective", "guardian")
OPTIONAL = (
    "explorer", "historian", "architect", "craftsman", "minimalist",
    "optimizer", "examiner", "diplomat", "sentinel", "watchman", "steward",
    "counselor", "equalizer", "operator", "responder", "accountant",
    "analyst", "integrator", "custodian",
)
# Standard assignments, then related disciplines to check more deeply.
SIGNALS = {
    "code": ("examiner", "architect craftsman minimalist historian"),
    "complex": ("architect craftsman minimalist examiner historian", "optimizer responder"),
    "high-risk": ("historian examiner responder operator", "architect minimalist"),
    "linked": ("diplomat operator examiner", "architect responder historian"),
    "api": ("diplomat examiner", "sentinel responder architect"),
    "ui": ("explorer equalizer examiner", "architect craftsman"),
    "data": ("custodian examiner", "optimizer steward operator"),
    "security": ("sentinel examiner", "steward responder"),
    "domain": ("historian explorer", "examiner architect"),
    "history": ("historian", "examiner"),
    "journey": ("explorer", "examiner"),
    "shared": ("architect diplomat", "minimalist historian craftsman"),
    "abstraction": ("architect minimalist craftsman", "historian"),
    "performance": ("optimizer", "responder examiner"),
    "tests": ("examiner", "craftsman"),
    "auth": ("sentinel examiner steward", "explorer historian responder"),
    "dependencies": ("watchman", "counselor operator"),
    "privacy": ("steward", "sentinel counselor"),
    "licensing": ("counselor", "watchman"),
    "accessibility": ("equalizer explorer", "examiner"),
    "deployment": ("operator responder", "sentinel examiner"),
    "migration": ("operator custodian examiner", "optimizer responder historian"),
    "reliability": ("responder", "operator examiner"),
    "billing": ("accountant custodian examiner", "explorer historian responder"),
    "analytics": ("analyst steward", "examiner diplomat"),
    "external": ("integrator diplomat responder", "architect steward sentinel"),
    "concurrency": ("custodian examiner", "responder optimizer"),
}
MANIFESTS = set("""
    package.json package-lock.json npm-shrinkwrap.json yarn.lock pnpm-lock.yaml
    bun.lock bun.lockb pyproject.toml poetry.lock pipfile pipfile.lock uv.lock
    gemfile gemfile.lock go.mod go.sum cargo.toml cargo.lock composer.json
    composer.lock pom.xml build.gradle build.gradle.kts gradle.lockfile
    packages.lock.json package.swift package.resolved podfile podfile.lock
    pubspec.yaml pubspec.lock mix.exs mix.lock
""".split())
TEST_DIRS = {"test", "tests", "spec", "specs", "__tests__"}
SOURCE = set("""
    .c .cc .cpp .cs .clj .ex .exs .fs .go .h .hpp .java .js .jsx .mjs .cjs
    .kt .kts .m .mm .php .pl .py .rb .rs .scala .sh .swift .ts .tsx
    .r .dart .lua .html .css .scss .vue .svelte .sql
""".split())


def path_signals(path: str) -> set[str]:
    """Conservative hints from artifact formats, never read or execute a path."""
    p = PurePosixPath(path.lower())
    name, ext = p.name, p.suffix
    directories = set(p.parts[:-1])
    signals = set()
    if name in MANIFESTS or re.fullmatch(r"requirements(?:-[^/]+)?\.txt", name):
        signals.add("dependencies")
    if name.partition(".")[0] in ("license", "licence", "copying", "notice"):
        signals.add("licensing")
    if (name.partition(".")[0] in ("dockerfile", "containerfile", "compose", "docker-compose")
            or ext in (".tf", ".tfvars", ".bicep") or ".github/workflows/" in p.as_posix()):
        signals.add("deployment")
    if ext in (".proto", ".graphql", ".graphqls") or name in {
            "openapi.yaml", "openapi.yml", "openapi.json", "swagger.json"}:
        signals.add("api")
    if ext in SOURCE:
        if (directories & TEST_DIRS or name.startswith("test_")
                or re.search(r"(?:[._](?:test|spec))\.[^.]+$", name)):
            signals.add("tests")
        else:
            signals.add("code")
            if ext in (".html", ".css", ".scss", ".vue", ".svelte", ".jsx", ".tsx"):
                signals.add("ui")
            if "migrations" in directories or "db/migrate/" in p.as_posix():
                signals.add("migration")
            if ext == ".sql":
                signals.add("data")
    return signals


def _label(technology: str) -> str:
    if not isinstance(technology, str) or any(not c.isprintable() for c in technology):
        raise ValueError("Use a printable technology label")
    label = technology.strip()
    if not 1 <= len(label) <= 128:
        raise ValueError("Use a technology label of 1–128 characters")
    return label


def _canonical(label: str) -> str:
    return unicodedata.normalize("NFC", label).casefold()


def technology_id(technology: str) -> str:
    """Stable even for punctuation, non-Latin labels and long common prefixes."""
    canonical = _canonical(_label(technology))
    slug = re.sub("[^a-z0-9]+", "-", canonical).strip("-")[:42].rstrip("-") or "specialist"
    digest = hashlib.sha256(canonical.encode()).hexdigest()[:16]
    return f"tech-{slug}-{digest}"


def plan(paths: list[str], signals: list[str], technologies: list[str],
         comprehensive: bool = False) -> dict:
    reasons = {role: ["required"] for role in CORE}
    labels = {}
    hints = set()
    for path in paths:
        hints.update(path_signals(path))
    declared = set(signals)
    scout = comprehensive or bool(declared & {"scout", "complex", "high-risk"})
    for signal in sorted((hints | declared) - {"scout"}):
        if signal in OPTIONAL + CORE:
            roles = [signal]
        elif signal in SIGNALS:
            base, deep = SIGNALS[signal]
            roles = base.split() + (deep.split() if comprehensive else [])
        else:
            raise ValueError(f"Unknown first-pass signal {signal!r}. See --list")
        for role in roles:
            reason = signal if signal in declared else f"path hint ({signal})"
            reasons.setdefault(role, []).append(reason)
    for technology in technologies:
        label = _label(technology)
        key = technology_id(label)
        if key in labels and _canonical(labels[key]) != _canonical(label):
            raise ValueError("Specialist ID collision. Supply more precise labels")
        labels.setdefault(key, label)
        reasons[key] = ["change-relevant specialty"]
    reviewers = [r for r in CORE + OPTIONAL if r in reasons] + sorted(labels)
    return {"reviewers": reviewers, "reasons": reasons, "technologies": labels, "scout": scout}


def select(paths: list[str], signals: list[str], technologies: list[str],
           comprehensive: bool) -> list[str]:
    return plan(paths, signals, technologies, comprehensive)["reviewers"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="show valid signals and reviewers")
    parser.add_argument("--path", action="append", default=[], help="changed path, repeatable")
    parser.add_argument("--signal", action="append", default=[], help="evidence signal or role ID, repeatable")
    parser.add_argument("--technology", action="append", default=[], help="specialty label, repeatable")
    parser.add_argument("--full", "--full-council", "--comprehensive", action="store_true",
                        help="Use Full Gauntlet depth and include relevant adjacent disciplines")
    args = parser.parse_args()
    if args.list:
        result = {"required": CORE, "optional": OPTIONAL, "second_pass_signal": "scout", "signals": {
            key: {"standard": base.split(), "extra_in_full": deep.split()}
            for key, (base, deep) in SIGNALS.items()}}
    else:
        try:
            result = plan(args.path, args.signal, args.technology, args.full)
        except ValueError as exc:
            parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

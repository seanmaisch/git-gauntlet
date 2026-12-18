"""Local, per-profile capability checks and versioned storage."""

import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile

import branch_context
import module_links
from profile_scan import (HANDLE, SENSITIVE, SHA, checkout, coauthor, git, history,
                          inventory, matches, now, pinned, since)


AREAS = (
    "stack", "tooling", "integrations", "deployment", "access", "data",
    "telemetry", "tests", "conventions", "architecture", "history", "product",
)
MATURITY = ("scaffold", "prototype", "active", "production", "inactive", "unknown")
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
REPO = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100}")


def key(value):
    if not REPO.fullmatch(value) or value.split("/")[1] in (".", ".."):
        raise ValueError("use an owner/name GitHub repository key")
    return value.lower()


def clean(value):
    if (not isinstance(value, str) or not (1 <= len(value.strip()) <= 450)
            or "\n" in value or SENSITIVE.search(value)):
        raise ValueError("use a short factual line without credentials, addresses or URLs")
    return value.strip()


def handles(values):
    if not all(HANDLE.fullmatch(name) for name in values):
        raise ValueError("invalid GitHub handle")
    return list(dict.fromkeys(name.lower() for name in values))


def new(login, aliases, orgs, years):
    if not 1 <= years <= 100:
        raise ValueError("lookback must be 1–100 years")
    return {"schema": 1, "salt": secrets.token_hex(16), "aliases": [],
            "identities": handles([login, *aliases]), "orgs": handles(orgs),
            "years": years, "repos": {}, "created": now()}


def canonical_mode(value):
    """Interpret old preferences and run records without rewriting them."""
    if value in ("full", "full-council", "comprehensive"):
        return "full"
    if value == "adaptive":
        return value
    raise ValueError("unknown review mode, choose adaptive or full")


def mode_name(value):
    return "Full Gauntlet" if canonical_mode(value) == "full" else "Adaptive"


def reviewer_limit(value):
    """Normalize CLI and stored limits without coercing booleans or floats."""
    if value == "auto":
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
        value = int(value)
    if type(value) is int and 1 <= value <= 100:
        return value
    raise ValueError("choose auto or a reviewer limit from 1 to 100")


def _default_root():
    """Keep profiles, prior runs and duplicate guards in a single private root."""
    parent = Path.home() / ".local" / "share"
    names = ("git-gauntlet", "code-council", "independent-review")
    populated = []
    for name in names:
        path = parent / name
        if path.is_symlink():
            raise ValueError("private data roots cannot be symlinks, set GIT_GAUNTLET_HOME")
        if path.exists():
            # Probe only for an entry, never read a profile in an unselected root.
            with os.scandir(path) as entries:
                if next(entries, None) is not None:
                    populated.append(path)
    if len(populated) > 1:
        raise ValueError("multiple private data roots contain files, select one via GIT_GAUNTLET_HOME")
    return populated[0] if populated else parent / names[0]


def data_root():
    keys = ("GIT_GAUNTLET_HOME", "CODE_COUNCIL_HOME", "INDEPENDENT_REVIEW_HOME")
    override = next((os.environ[k] for k in keys if k in os.environ), None)
    root = Path(override).expanduser() if override is not None else _default_root()
    if not root.is_absolute():
        raise ValueError("choose an absolute private data directory")
    if Path(__file__).resolve().parents[1] in [root.resolve(), *root.resolve().parents]:
        raise ValueError("private data must stay outside the installed skill")
    return root


def location(profile_id, create=False):
    if not SLUG.fullmatch(profile_id):
        raise ValueError("use a lowercase profile slug")
    root = data_root()
    for directory in (root, root / "profiles"):
        if create:
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if directory.is_symlink():
            raise ValueError("private directories must not be symlinks")
        if directory.exists():
            info = directory.stat()
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("private data directories must be owned by you with mode 0700")
    return root / "profiles" / (profile_id + ".json")


def load(profile_id):
    path = location(profile_id)
    if not path.exists():
        raise ValueError("missing profile, complete onboarding first")
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_nlink != 1):
        raise ValueError("profile must be a private, owner-only regular file")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1:
        raise ValueError("unsupported profile schema, keep the original and use a compatible version")
    return data


@contextlib.contextmanager
def edit(profile_id, create=False):
    path = location(profile_id, create=create)
    if not path.parent.exists():
        raise ValueError("missing profile, complete onboarding first")
    lock = path.with_name(hashlib.sha256(profile_id.encode()).hexdigest() + ".lock")
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        if create and (path.exists() or path.is_symlink()):
            raise ValueError("profile already exists, choose a different slug")
        data = {} if create else load(profile_id)
        yield data
        if not data:  # Explicit reset
            path.unlink()
            return
        fd, temporary = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)


def approved(profile, repo):
    value = profile["repos"].get(key(repo))
    if not value:
        raise ValueError("unapproved repository, ask the user before expanding scope")
    return value


def require_scope(profile_id, repo, path, login=None):
    profile = load(profile_id)
    entry = approved(profile, repo)
    if str(Path(path).expanduser().resolve()) != entry["path"]:
        raise ValueError("checkout differs from approved path")
    primary = profile["identities"][0]
    if login is not None and login.lower() != primary:
        raise ValueError("GitHub account differs from profile login")
    return primary


def identities(profile_id):
    return load(profile_id)["identities"]


def matches_email(profile_id, address):
    return matches(load(profile_id), address)


def missing(entry):
    return [name for name in AREAS if name not in entry["areas"]]


def require_ready(profile_id, repos, heads=None):
    profile = load(profile_id)
    revisions = {key(repo): sha for repo, sha in (heads or {}).items()}
    if not repos:
        raise ValueError("provide at least one repository")
    # Complete setup for every project in the approved workspace.
    for repo, entry in profile["repos"].items():
        if not entry.get("scan") or missing(entry):
            raise ValueError(f"{repo} needs discovery, inspect profile status")
    for repo in repos:
        entry = approved(profile, repo)
        cutoff = entry["scan"].get("since")
        if cutoff and cutoff != since(profile["years"]):
            raise ValueError(f"{repo} lookback window changed, repeat the discovery scan")
        if heads is not None and revisions.get(key(repo)) != entry["scan"]["rev"]:
            raise ValueError(f"{repo} requires a scan of the reviewed revision")


def check_commits(profile, path, rev, commits, personal, cutoff):
    """A citation must still be reachable and inside the rolling review window."""
    for sha in commits:
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("use a full commit SHA")
        pinned(path, sha)
        git(path, "merge-base", "--is-ancestor", sha, rev)
        metadata = git(path, "log", "-1", "--no-notes", "--no-show-signature",
                       "--format=%aI%x00%cI%x00%ae%x00%(trailers:key=Co-authored-by,valueonly)",
                       sha, "--")
        authored, committed, email, trailers = metadata.split("\0")
        commit_day = dt.datetime.fromisoformat(committed).astimezone(dt.timezone.utc).date()
        if min(authored[:10], commit_day.isoformat()) < cutoff:
            raise ValueError("commit outside approved historical lookback")
        if personal and not (matches(profile, email) or coauthor(profile, trailers)):
            raise ValueError("personal evidence must match a contribution identity or trailer")


def context(profile, repo, compare=None):
    """Compute fresh leads without persisting branch names or access decisions."""
    entry = approved(profile, repo)
    path = entry["path"]
    if str(Path(path).resolve()) != path or checkout(path) != path:
        raise ValueError("approved checkout changed")
    rev = entry.get("scan", {}).get("rev")
    if not rev:
        raise ValueError("scan the intended revision first")
    pinned(path, rev)
    return discover(profile, repo, path, rev, compare)


def discover(profile, repo, path, rev, compare=None):
    branches = branch_context.discover(path, rev)
    result = {"rev": rev, "branches": branches,
              "submodules": module_links.discover(path, rev, key(repo), profile["repos"])}
    if compare is not None:
        leads = [branches["default"], *branches["candidates"]]
        if compare == rev or not any(r and r["rev"] == compare for r in leads):
            raise ValueError("choose a distinct current tip from context, then recheck its relevance")
        other = inventory(path, pinned(path, compare))
        result["comparison"] = {
            "rev": compare, "languages": sorted(other["languages"]),
            "marker_count": len(other["markers"]), "parser_gaps": other["parser_gaps"],
            "submodules": module_links.discover(path, compare, key(repo), profile["repos"]),
        }
    return result


def refresh(profile, repo, rev):
    entry = approved(profile, repo)
    path = entry["path"]
    if str(Path(path).resolve()) != path or checkout(path) != path:
        raise ValueError("approved checkout changed")
    pinned(path, rev)
    previous = entry.get("scan", {})
    current = {"rev": rev, **inventory(path, rev), **history(profile, path, rev),
               "scanned": now()}
    # Compare pointers even when the mapping file is unchanged. Keep branch
    # names, remote URLs and approval decisions out of durable inventory.
    leads = discover(profile, repo, path, rev)
    current["gitlinks"] = {link["path"]: link["commit"] for link in leads["submodules"]["links"]}
    current["omitted_gitlinks"] = leads["submodules"]["omitted"]
    packages = {m for m, digest in current["markers"].items()
                if previous.get("markers", {}).get(m) != digest}
    removed = set(previous.get("markers", {})) - set(current["markers"])
    old = set(previous.get("languages", {}))
    new = set(current["languages"])
    other = set(current["other_extensions"]) - set(previous.get("other_extensions", {}))
    changed = set()
    if previous.get("rev") and previous["rev"] != rev:
        try:
            changed = set(git(path, "diff", "--no-textconv", "--no-ext-diff",
                              "--no-renames", "--name-only", "-z", previous["rev"],
                              rev, "--").split("\0"))
        except ValueError:
            # The old head may have been garbage-collected. Revalidate all.
            changed = None
    revisit = []
    history_changed = any(previous.get(k) != current[k]
                          for k in ("inspect_commits", "history_signals"))
    for area, fact in list(entry["areas"].items()):
        # A sibling branch can have identical files and signal samples. The
        # rolling cutoff can also pass a citation without any head change.
        invalid = False
        try:
            check_commits(profile, path, rev, fact.get("commits", []),
                          fact.get("personal"), current["since"])
        except ValueError:
            invalid = True
        if (invalid or changed is None or set(fact["paths"]).intersection(changed)
                or (area == "architecture" and (".gitmodules" in changed
                    or current["gitlinks"] != previous.get("gitlinks", {})
                    or ((previous.get("omitted_gitlinks") or current["omitted_gitlinks"])
                        and previous.get("rev") != rev)))
                or (area == "product" and fact.get("maturity") and previous.get("rev") != rev)
                or (area in ("stack", "tooling") and (old != new or packages or removed or other))
                or (area == "history" and history_changed)):
            revisit.append(area)
            del entry["areas"][area]
    entry["scan"] = current
    return {"rev": rev, "context": leads, "new_languages": sorted(new - old), "lost_languages": sorted(old - new),
            "unclassified_new_extensions": sorted(other), "changed_manifests": sorted(packages),
            "removed_manifests": sorted(removed), "revisit": revisit, "remaining": missing(entry),
            "parser_gaps": current["parser_gaps"], "shallow": current["shallow"]}


def assess(profile, entry, payload):
    path = entry["path"]
    if str(Path(path).resolve()) != path or checkout(path) != path:
        raise ValueError("approved checkout changed")
    rev = entry.get("scan", {}).get("rev")
    if not rev or payload.get("rev") != rev:
        raise ValueError("assess the latest scanned revision")
    areas = payload.get("areas")
    if not isinstance(areas, dict) or not areas or not set(areas).issubset(AREAS):
        raise ValueError("provide one or more known discovery areas")
    for area, item in areas.items():
        if not isinstance(item, dict) or set(item) - {
                "status", "summary", "paths", "commits", "personal", "maturity", "next_check"}:
            raise ValueError("unexpected assessment fields")
        state = item.get("status")
        if state not in ("observed", "not-found", "limited"):
            raise ValueError("use observed, not-found or limited")
        paths, commits = item.get("paths", []), item.get("commits", [])
        if not isinstance(paths, list) or not isinstance(commits, list):
            raise ValueError("paths and commits must be lists")
        if state == "observed" and not (paths or commits):
            raise ValueError("observations require repository evidence")
        for path in paths:
            clean(path)
            if (path.startswith("/") or ".." in Path(path).parts or
                    git(entry["path"], "cat-file", "-t", rev + ":" + path).strip() != "blob"):
                raise ValueError("cite an existing file in this revision")
        personal = item.get("personal")
        if personal is not None:
            if not commits or state != "observed":
                raise ValueError("personal work requires a cited contribution")
            personal = clean(personal)
        check_commits(profile, entry["path"], rev, commits, personal, since(profile["years"]))
        fact = {"status": state, "summary": clean(item.get("summary")),
                "paths": paths, "commits": commits, "personal": personal,
                "rev": rev, "checked": now()}
        if "maturity" in item:
            level = item["maturity"]
            if area != "product" or level not in MATURITY:
                raise ValueError("use a supported maturity only for product")
            if level != "unknown" and (state == "not-found" or not (paths or commits)):
                raise ValueError("support project maturity with pinned evidence")
            fact["maturity"] = level
        if "next_check" in item:
            if state != "limited":
                raise ValueError("next_check belongs to a limited area")
            fact["next_check"] = clean(item["next_check"])
        entry["areas"][area] = fact


def status(profile):
    preferences = {"mode": "adaptive", "limit": "auto", **profile.get("preferences", {})}
    preferences["mode"] = canonical_mode(preferences["mode"])
    preferences["limit"] = reviewer_limit(preferences["limit"])
    return {"identities": profile["identities"], "orgs": profile["orgs"],
            "preferences": preferences,
            "years": profile["years"], "repositories": {
                repo: {"path": entry["path"], "relationship": entry["relationship"],
                       "rev": entry.get("scan", {}).get("rev"), "remaining": missing(entry),
                       "maturity": entry["areas"].get("product", {}).get("maturity", "unknown"),
                       "gaps": {n: {"reason": a["summary"], "rev": a.get("rev"),
                                    "next_check": a.get("next_check")}
                                for n, a in entry["areas"].items() if a["status"] == "limited"},
                       "limitations": [n for n, a in entry["areas"].items() if a["status"] == "limited"],
                       "lessons": list(entry["lessons"])}
                for repo, entry in profile["repos"].items()}}

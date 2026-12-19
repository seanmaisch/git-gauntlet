"""Read-only review scope. No checkout, fetch, PR comments, or review endpoints."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from typing import Protocol


REPO = re.compile(r"[a-z0-9][a-z0-9_-]*/(?!\.{1,2}$)[a-z0-9_.-]+", re.I | re.ASCII)
LOGIN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*")
SHA = re.compile("[0-9a-f]{40}")


def author_login(value):
    """Retain the exact GitHub login or withhold the mention. Never repair an actor name."""
    if (isinstance(value, str) and len(value) <= 39 and LOGIN.fullmatch(value)
            and value[-1].isalnum() and "--" not in value and value.lower() != "ghost"):
        return value
    return None


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _git(checkout, *args, raw=False):
    # Only a trusted, approved local object store. Do not execute diff drivers,
    # inherit a caller's index/replace refs, or let a partial clone fetch.
    env = {
        "PATH": os.environ["PATH"], "LC_ALL": "C",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1", "GIT_LITERAL_PATHSPECS": "1",
        "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
    }
    cmd = ["git", "--no-replace-objects", "--no-pager",
           "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
           *args]
    result = subprocess.run(cmd, cwd=checkout, env=env, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=120)
    _require(result.returncode == 0,
             f"git {args[0]} failed. Verify approved checkout, history and exact PR objects.")
    if raw:
        return result.stdout
    try:
        return result.stdout.decode("utf-8")
    except UnicodeError:
        raise ValueError("Non-UTF8 path. Map raw Git path bytes manually before proceeding.") from None


def _compare(checkout, base, head):
    _require(SHA.fullmatch(base) and SHA.fullmatch(head), "Expected full commit IDs.")
    root = _git(checkout, "rev-parse", "--show-toplevel").removesuffix("\n")
    _require(Path(root).resolve() == checkout.resolve(), "Use the approved checkout root.")
    _require(_git(checkout, "rev-parse", "--is-shallow-repository").strip() == "false",
             "Shallow history. Obtain complete approved history before pinning.")
    grafts = _git(checkout, "rev-parse", "--git-path", "info/grafts").rstrip("\n")
    _require(not (checkout / grafts).exists(), "Grafts may alter history. Use a clean clone.")
    for sha in (base, head):
        _require(_git(checkout, "cat-file", "-t", sha).strip() == "commit",
                 "Expected a commit object.")
    bases = _git(checkout, "merge-base", "--all", base, head).splitlines()
    _require(len(bases) == 1, "Ambiguous merge base. Resolve the comparison manually.")
    commits = set(_git(checkout, "rev-list", f"{base}..{head}", "--").splitlines())
    paths = _git(checkout, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                 "--ignore-submodules=none", "--name-only", "-z", bases[0], head, "--")
    return bases[0], paths.rstrip("\0").split("\0") if paths else [], commits


class Provider(Protocol):
    def read(self, repo: str, number: int) -> tuple[dict, dict, dict]:
        """Return normalized PR metadata, oid -> ordered author logins, and transient brief.

        Null author slots mean incomplete attribution. Include coauthors.
        Implement only read operations. Bind pagination to one immutable revision.
        """
        ...


class GitHub:
    # An allowlisted query keeps all comment/review threads out of the investigation.
    query = """query($owner:String!, $name:String!, $n:Int!, $cursor:String) {
      viewer { login }
      repository(owner:$owner, name:$name) {
        nameWithOwner
        pullRequest(number:$n) {
          number state title body author { __typename login }
          baseRefName baseRefOid headRefName headRefOid headRepository { nameWithOwner }
          commits(first:100, after:$cursor) {
            totalCount pageInfo { hasNextPage endCursor }
            nodes { commit { oid authors(first:100) {
              pageInfo { hasNextPage } nodes { user { login } }
            } } }
          }
        }
      }
    }"""

    @staticmethod
    def _request(request):
        response = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "graphql", "--input", "-"],
            input=json.dumps(request).encode(), capture_output=True, timeout=90,
            env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"})
        _require(response.returncode == 0,
                 "GitHub query failed. Check gh authentication, read access and rate limits.")
        result = json.loads(response.stdout)
        _require(not result.get("errors"), "Incomplete GitHub response. Resolve before retry.")
        return result["data"]

    def viewer(self):
        return self._request({"query": "query { viewer { login } }"})["viewer"]["login"].lower()

    def _page(self, repo, number, cursor):
        owner, name = repo.split("/")
        return self._request({"query": self.query, "variables": {
            "owner": owner, "name": name, "n": number, "cursor": cursor}})

    def read(self, repo, number):
        cursor = None
        seen = set()
        first = None
        authors = {}
        while True:
            data = self._page(repo, number, cursor)
            repository = data.get("repository")
            _require(repository and repository["nameWithOwner"].lower() == repo,
                     "Repository missing or moved. Reconfirm approved scope.")
            pr = repository.get("pullRequest")
            _require(pr and pr["number"] == number, "Unavailable PR or unexpected number.")
            connection = pr["commits"]
            brief = {"title": pr["title"], "body": pr["body"]}
            fork = pr["headRepository"]
            viewer = data["viewer"]["login"].lower()
            _require(LOGIN.fullmatch(viewer), "Expected authenticated human GitHub viewer.")
            actor = pr.get("author")
            # A bot's GraphQL login can look like a different user's mention.
            author = actor.get("login") if isinstance(actor, dict) and actor.get("__typename") == "User" else None
            meta = {
                "provider": "github", "repo": repo, "number": number,
                "url": f"https://github.com/{repo}/pull/{number}",
                "viewer": viewer, "author": author,
                "base": pr["baseRefOid"], "head": pr["headRefOid"],
                "base_ref": pr["baseRefName"], "head_ref": pr["headRefName"],
                "head_repo": fork["nameWithOwner"].lower() if fork else None,
                "state": pr["state"], "commit_count": connection["totalCount"],
                "requirements_sha256": hashlib.sha256(
                    json.dumps(brief, sort_keys=True).encode()).hexdigest(),
            }
            if first is None:
                first = meta
            _require(meta == first, "PR or viewer changed during pagination. Start over.")
            for entry in connection["nodes"]:
                commit = entry["commit"]
                oid = commit["oid"]
                _require(SHA.fullmatch(oid) and oid not in authors, "Invalid PR commit page.")
                actors = commit["authors"]
                rows = [(a and a.get("user") or {}).get("login") for a in actors["nodes"]]
                if actors["pageInfo"]["hasNextPage"] or not rows:
                    rows.append(None)  # Do not infer independence from truncated attribution.
                authors[oid] = rows
            page = connection["pageInfo"]
            if not page["hasNextPage"]:
                return meta, authors, brief
            cursor = page["endCursor"]
            _require(cursor and cursor not in seen and len(authors) < meta["commit_count"],
                     "Unstable commit pagination. Retry with a stable PR.")
            seen.add(cursor)


def _pin(repo, number, checkout, identities, provider):
    repo = repo.lower()
    _require(REPO.fullmatch(repo) and type(number) is int and number > 0,
             "Expected OWNER/REPO and a positive PR number.")
    _require(all(LOGIN.fullmatch(i) for i in identities), "Use confirmed GitHub logins only.")
    path = Path(checkout)
    _require(path.is_absolute() and path.is_dir(), "Pass the approved absolute checkout path.")
    meta, authors, brief = provider.read(repo, number)
    _require(meta["repo"] == repo and meta["number"] == number, "Unexpected scope.")
    merge_base, paths, commits = _compare(path, meta["base"], meta["head"])
    account = {meta["viewer"].lower(), *(i.lower() for i in identities)}
    meta["author"] = author_login(meta.get("author"))
    author = (meta["author"] or "").lower()
    matches = [(oid, index) for oid in commits.intersection(authors)
               for index, login in enumerate(authors[oid]) if login and login.lower() in account]
    unresolved = sum(not login for logins in authors.values() for login in logins)
    complete = len(authors) == meta["commit_count"] and set(authors) == commits
    if author in account:
        role = "author"
    elif matches:
        role = "contributor"
    elif author and complete and not unresolved:
        role = "independent"
    else:
        role = "unknown"
    removed = _git(path, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                   "--ignore-submodules=none", "--diff-filter=D", "--name-only", "-z",
                   merge_base, meta["head"], "--")
    meta.update(deleted=removed.rstrip("\0").split("\0") if removed else [],
                merge_base=merge_base, paths=paths, relationship=role, attribution={
        "pr_author_resolved": bool(author), "commit_set_complete": complete,
        "unresolved_author_slots": unresolved,
        "authored": sorted({oid for oid, i in matches if i == 0}),
        "coauthored": sorted({oid for oid, i in matches if i > 0}),
    })
    return meta, brief


def pin(repo, number, checkout, identities=(), *, provider=None):
    """Call only for an approved repo/checkout, with independently confirmed login aliases."""
    return _pin(repo, number, checkout, identities, provider or GitHub())[0]


# Screening is intentionally conservative and incomplete. The Chief still
# reviews the explicit allowlist for secrets before materializing any files.
_RISKY_NAME = re.compile(
    r"(^|/)(\.|AGENTS\.md$|CLAUDE\.md$|id_rsa|id_ed25519)|"
    r"(secret|credential|password|token|private[-_]?key)|\.(pem|key|p12|pfx|jks|env)$", re.I)
_RISKY_CONTENT = re.compile(
    rb"-----BEGIN [^\n]*PRIVATE KEY|(?:gh[pousr]_|github_pat_|AKIA)[A-Za-z0-9_]{12,}|"
    rb"(?:password|token|secret|api[-_]?key)[\s\"']*[:=]\s*['\"]?[^\s'\"$]{6,}|"
    rb"https?://[^\s/:@]{1,256}:[^\s/@]{1,1024}@", re.I)


def export(checkout, revision, allowlist, destination):
    """Create an inert subset of a pinned tree. No checkout, filters, archive or hooks."""
    _require(SHA.fullmatch(revision) and destination.is_absolute(), "Invalid export target.")
    _require(type(allowlist) is list and 0 < len(allowlist) <= 1000 and
             all(type(x) is str for x in allowlist), "List 1–1000 exact paths.")
    _require(len(set(allowlist)) == len(allowlist), "Duplicate export paths.")
    _require(not destination.resolve().is_relative_to(Path(checkout).resolve()),
             "Export outside the checkout.")
    parent = destination.parent.stat()
    _require(parent.st_uid == os.getuid() and not parent.st_mode & 0o077,
             "Use an owner-only scratch parent (0700).")
    written, skipped, selected = [], {}, []
    for name in allowlist:
        if (not name.isprintable() or "\\" in name or ":" in name or
                any(part in {"", ".", ".."} for part in name.split("/")) or
                _RISKY_NAME.search(name)):
            skipped[name] = "unsafe or sensitive path"
        else:
            selected.append(name)
    _require(sum(len(os.fsencode(n)) + 1 for n in selected) <= 65536,
             "Path list exceeds 64 KiB. Split the export.")
    files = {}
    if selected:
        listing = _git(checkout, "ls-tree", "-lz", "--full-tree", revision, "--", *selected)
        for entry in listing.split("\0"):
            if entry:
                meta, name = entry.split("\t", 1)
                files[name] = meta.split()
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    remaining = 32 * 1024 * 1024
    for name in selected:
        if name not in files:
            skipped[name] = "missing"
            continue
        mode, kind, oid, size = files[name]
        if mode not in {"100644", "100755"} or kind != "blob":
            skipped[name] = "link or non-file"
            continue
        if int(size) > min(remaining, 2 * 1024 * 1024):
            skipped[name] = "size limit"
            continue
        blob = _git(checkout, "cat-file", "blob", oid, raw=True)
        if b"\0" in blob or _RISKY_CONTENT.search(blob) or blob.startswith(
                b"version https://git-lfs.github.com/spec/"):
            skipped[name] = "binary, LFS or sensitive content"
            continue
        target = destination / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
            f.write(blob)
        written.append(name)
        remaining -= len(blob)
    return {"revision": revision, "written": written, "skipped": skipped}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", help="Approved OWNER/REPO on github.com")
    parser.add_argument("number", type=int)
    parser.add_argument("checkout", type=Path, help="Absolute path to approved checkout")
    parser.add_argument("--profile", required=True, help="Approved workspace ID")
    parser.add_argument("--check", type=Path, help="Require this exact prior scope JSON")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--requirements", action="store_true",
                        help="With --check, return untrusted title/body instead of pins")
    mode.add_argument("--export", type=Path, help="With --check, export selected text paths (JSON array)")
    parser.add_argument("--into", type=Path, help="New, absolute private destination for --export")
    parser.add_argument("--tree", choices=["head", "base", "merge_base"], default="head")
    args = parser.parse_args()
    if bool(args.export) != bool(args.into) or (args.export and not args.check):
        parser.error("--export requires both --into and --check")
    if args.requirements and not args.check:
        parser.error("--requirements requires --check")
    try:
        from profile_store import require_scope, identities

        account = require_scope(args.profile, args.repo.lower(), str(args.checkout))
        expected = json.loads(args.check.read_text(encoding="utf-8")) if args.check else None
        provider = GitHub()
        _require(account.lower() == provider.viewer(), "Authenticated account differs from profile.")
        meta, brief = _pin(args.repo, args.number, args.checkout, identities(args.profile), provider)
        _require(account.lower() == meta["viewer"], "Authenticated account differs from profile.")
        if args.check and expected != meta:
            parser.error("Scope changed. Re-pin, reassess dependencies and renew approval.")
        result = brief if args.requirements else meta
        if args.export:
            allowlist = json.loads(args.export.read_text(encoding="utf-8"))
            result = export(args.checkout, meta[args.tree], allowlist, args.into)
        print(json.dumps(result, sort_keys=True))
    except (OSError, subprocess.TimeoutExpired):
        parser.error("Could not read scope. Check paths, Git, gh and connectivity.")
    except (TypeError, KeyError, AttributeError, json.JSONDecodeError, UnicodeError):
        parser.error("Malformed scope or provider response. Stop and verify.")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

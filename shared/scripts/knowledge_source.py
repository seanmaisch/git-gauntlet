"""Bounded data-only reads. Callers authorize each canonical checkout and exact revision."""
import json
import os
from pathlib import Path
import re

from profile_scan import git_output
import rules
import scope


def location(level):
    if level == "repository":
        return ".git-gauntlet/manifest.json"
    if level in ("organization", "domain"):
        return "review-knowledge/manifest.json"
    raise ValueError("Unknown knowledge scope")


def validate(document, level):
    """Domain and organization rows may share a manifest. Repository rows stay local."""
    target = location(level)
    if (not isinstance(document, dict) or set(document) != {"schema", "rules"}
            or type(document["schema"]) is not int or document["schema"] != 1
            or not isinstance(document["rules"], list)):
        raise ValueError("Supply schema 1 and a list of rules")
    rows, seen = [], set()
    for entry in document["rules"]:
        if not isinstance(entry, dict) or location(entry.get("scope")) != target:
            raise ValueError("Rule belongs in another knowledge source")
        domain = entry["scope"] == "domain"
        if set(entry) != ({"scope", "domain", "rule"} if domain else {"scope", "rule"}):
            raise ValueError("Use only scope, rule and a domain slug for domain rules")
        row = dict(scope=entry["scope"], rule=rules.validate(entry["rule"]))
        if domain:
            row["domain"] = rules._slug(entry["domain"])
        ident = row["rule"]["id"]
        if ident in seen:
            raise ValueError("Duplicate rule ID within manifest")
        seen.add(ident)
        rows.append(row)
    result = dict(schema=1, rules=rows)
    if len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()) > rules.MAX_BYTES:
        raise ValueError("Knowledge manifest exceeds 256 KiB")
    return result


def _git(root, *args, limit=8192):
    # The shared runner blocks inherited Git state, hooks, network protocols and lazy fetch.
    with git_output(root, "--no-replace-objects", "--literal-pathspecs", *args) as stream:
        raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Knowledge source exceeds the permitted size")
    return raw


def _root(path, *revisions):
    root = Path(path)
    if (not root.is_absolute() or not root.is_dir() or root.resolve() != root
            or _git(root, "rev-parse", "--show-toplevel") != os.fsencode(root) + b"\n"):
        raise ValueError("Require an approved absolute checkout root")
    for rev in revisions:
        if (not isinstance(rev, str) or not scope.SHA.fullmatch(rev)
                or _git(root, "rev-parse", "--verify", rev + "^{commit}") != rev.encode() + b"\n"):
            raise ValueError("Require a full lowercase local commit ID")
    return root


def check_base(path, commit, base):
    """Never authorize policy introduced by the reviewed head itself."""
    root = _root(path, commit, base)
    grafts = root / os.fsdecode(_git(root, "rev-parse", "--git-path", "info/grafts").removesuffix(b"\n"))
    if (grafts.exists() or grafts.is_symlink()
            or _git(root, "rev-parse", "--is-shallow-repository") != b"false\n"):
        raise ValueError("Use ungrafted, complete history for knowledge ancestry")
    if _git(root, "merge-base", commit, base) != commit.encode() + b"\n":
        raise ValueError("Knowledge revision must be an ancestor of the reviewed base or the base itself")


def read(path, commit, level):
    """Read a single regular blob directly from Git, ignoring the index and worktree."""
    name = location(level)
    root = _root(path, commit)
    raw = _git(root, "ls-tree", "-lz", "--full-tree", commit, "--", name)
    entry = re.fullmatch(rb"100644 blob ([0-9a-f]{40}) +([0-9]+)\t" + re.escape(name.encode()) + rb"\0", raw)
    if not entry:
        raise ValueError(f"Require a regular, non-executable blob at {name} in the approved commit")
    size = int(entry[2])
    if size > rules.MAX_BYTES:
        raise ValueError("Knowledge manifest exceeds 256 KiB")
    blob = _git(root, "cat-file", "blob", entry[1].decode(), limit=size)
    if len(blob) != size:
        raise ValueError("Truncated knowledge manifest")
    return validate(rules.parse(blob), level)

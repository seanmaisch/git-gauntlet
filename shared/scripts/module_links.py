"""Read direct submodule declarations and gitlinks from one pinned local tree."""
from collections import defaultdict
import re

import profile_scan as scan


MAX_LINKS = 64
MAX_CONFIG = 64 << 10
REPOSITORY = re.compile(r"[a-z0-9][a-z0-9-]{0,38}/[a-z0-9_.-]{1,100}")


def _target(url, owner_repo):
    """Keep only a GitHub repository key. A declaration cannot grant access."""
    if not url.isascii():
        return None
    value = url.lower()
    for prefix in ("https://github.com/", "ssh://git@github.com/", "git@github.com:"):
        if value.startswith(prefix):
            name = value[len(prefix):]
            break
    else:
        if not (REPOSITORY.fullmatch(owner_repo) and value.startswith("../")
                and value.endswith(".git") and value.count("/") == 1):
            return None
        name = owner_repo.split("/")[0] + "/" + value[3:]
    name = name.removesuffix(".git")
    if (REPOSITORY.fullmatch(name) and name.split("/")[1] not in (".", "..")
            and not scan.SENSITIVE.search(name)):
        return name
    return None


def _mappings(path, blob, owner_repo):
    # Use Git's quoting and subsection rules, with no includes, worktree
    # overrides or URL rewriting. Never retain or report the raw values.
    raw = scan.git(path, "cat-file", "blob", blob, limit=MAX_CONFIG)
    if "\0" in raw or "\ufffd" in raw:
        raise ValueError("Invalid configuration encoding")
    config = scan.git(path, "config", "--blob", blob, "--no-includes",
                      "--null", "--list", limit=MAX_CONFIG * 4)
    sections = defaultdict(dict)
    for field in config.split("\0"):
        name, _, value = field.partition("\n")
        if name.startswith(("include.", "includeif.")):
            raise ValueError("Unsupported include")
        match = re.fullmatch(r"submodule\.(.+)\.(path|url)", name)
        if match:
            section = sections[match[1]]
            if match[2] in section:
                raise ValueError("Repeated submodule key")
            section[match[2]] = value
    targets = {}
    for section in sections.values():
        relative = section.get("path")
        if not relative or relative in targets:
            raise ValueError("Ambiguous submodule path")
        targets[relative] = _target(section.get("url", ""), owner_repo)
    return targets


def discover(path, rev, owner_repo, approved):
    """Report only pinned local evidence. Never initialize or follow a link."""
    scan.pinned(path, rev)
    allowed = set(approved)
    links, issues, omitted, blob = [], [], 0, None
    with scan.git_output(path, "ls-tree", "-r", "-z", "--full-tree", rev) as stream:
        for row in scan.fields_from(stream):
            meta, name = row.split("\t", 1)
            mode, kind, oid = meta.split()
            if name == ".gitmodules" and mode in ("100644", "100755") and kind == "blob":
                blob = oid
            if mode != "160000" or kind != "commit":
                continue
            if (len(links) >= MAX_LINKS or len(name) > 450 or not name.isprintable()
                    or "\ufffd" in name or scan.SENSITIVE.search(name)
                    or "\\" in name or ":" in name or set(name.split("/")) & {"", ".", ".."}):
                omitted += 1
                continue
            links.append(dict(path=name, commit=oid, target=None, approved=False))
    if omitted:
        issues.append("Some gitlinks were withheld or exceeded the discovery limit")
    if blob:
        try:
            targets = _mappings(path, blob, owner_repo)
        except ValueError:
            issues.append("Inspect missing, oversized or ambiguous submodule configuration")
        else:
            for item in links:
                target = targets.get(item["path"])
                item.update(target=target, approved=target is not None and target in allowed)
            if any(not item["target"] for item in links):
                issues.append("Some gitlinks have no supported repository mapping")
            if not omitted and targets.keys() - {item["path"] for item in links}:
                issues.append("Some submodule declarations lack matching gitlinks")
    elif links:
        issues.append("No regular .gitmodules file for pinned gitlinks")
    return dict(links=links, omitted=omitted, issues=issues)

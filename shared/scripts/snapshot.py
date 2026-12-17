"""Build a transient, allowlisted text comparison. Human screening is still required."""
from pathlib import PurePosixPath
import re

import knowledge_source as git
import scope


MAX_FILES = 32
MAX_BLOB = 64 * 1024
MAX_TOTAL = 192 * 1024
_PRIVATE = re.compile(
    r"config|settings|keychain|passwd|auth[-_]?key|service[-_]?account|review-knowledge|"
    r"answer|solution|ground[-_ ]?truth|rubric|expected[-_ ]?results?|grading|"
    r"\.(?:patch|diff|ini|cfg|conf|toml|properties|crt|der|sqlite3?|db)$", re.I)
_LEAK = re.compile(
    rb"(?<![a-f0-9])(?:[a-f0-9]{40}|[a-f0-9]{64})(?![a-f0-9])|"
    rb"\b[A-Za-z0-9_.+-]+@[a-z0-9.-]+\.[a-z]{2,}\b|\bbearer\s+[a-z0-9._-]{8,}|"
    rb"answer[-_ ]?key|ground[-_ ]?truth|expected[-_ ]?answer|github\.com/[^\s]+/(?:pull|commit)/|"
    rb"version https://git-lfs.github.com/spec/", re.I)


def _safe(name):
    return (isinstance(name, str) and name.isprintable() and len(name.encode()) <= 256
            and name.strip() == name and not re.search(r"[\\:*?\[\]{}]", name)
            and all(p not in ("", ".", "..") for p in name.split("/"))
            and not scope._RISKY_NAME.search(name) and not _PRIVATE.search(name)
            and not _LEAK.search(name.encode()))


def _entries(root, revision, names):
    raw = git._git(root, "ls-tree", "-lz", "--full-tree", revision, "--", *names, limit=16384)
    for row in raw.split(b"\0"):
        if row:
            meta, name = row.decode("utf-8").split("\t", 1)
            yield name, meta.split()


def _tree(root, rev, files):
    entries = dict(_entries(root, rev, files))
    # A missing child can disguise a directory replaced by a symlink or gitlink.
    parents = {str(p) for f in files if f not in entries for p in PurePosixPath(f).parents if p.parts}
    if parents:
        if sum(len(p.encode()) + 1 for p in parents) > 65536:
            raise ValueError("Too many missing path components")
        for _, meta in _entries(root, rev, sorted(parents)):
            if meta[:2] != ["040000", "tree"]:
                raise ValueError("A selected path crosses a non-directory")
    return entries


def _text(blob, root):
    if scope._RISKY_CONTENT.search(blob) or _LEAK.search(blob) or str(root).encode() in blob:
        raise ValueError("Possible private content or answer in snapshot")
    text = blob.decode("utf-8")
    if any(not c.isprintable() and c not in "\n\r\t" for c in text):
        raise ValueError("Supply ordinary UTF-8 text files only")
    return text


def build(path, base, head, files):
    """Return only selected names and paired texts. An absent side is None."""
    if (not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES
            or not all(_safe(name) for name in files) or len(set(files)) != len(files)):
        raise ValueError("Select 1–32 distinct, safe relative paths up to 256 bytes each")
    root = git._root(path, base, head)
    # Require ungrafted full history before computing the merge base.
    git.check_base(root, base, base)
    bases = git._git(root, "merge-base", "--all", base, head).decode("ascii").splitlines()
    if len(bases) != 1 or not scope.SHA.fullmatch(bases[0]) or bases[0] == head:
        raise ValueError("Require a unique merge base and a nonempty change")
    result = {name: {"before": None, "after": None} for name in files}
    remaining = MAX_TOTAL
    for side, rev in (("before", bases[0]), ("after", head)):
        for name, meta in _tree(root, rev, files).items():
            mode, kind, oid, size = meta
            if (name not in result or mode not in ("100644", "100755") or kind != "blob"
                    or not scope.SHA.fullmatch(oid) or int(size) > min(remaining, MAX_BLOB)):
                raise ValueError("Require regular text blobs, 64 KiB each and 192 KiB combined")
            blob = git._git(root, "cat-file", "blob", oid, limit=int(size))
            if len(blob) != int(size):
                raise ValueError("Incomplete Git blob")
            result[name][side] = _text(blob, root)
            remaining -= len(blob)
    if any(row["before"] is row["after"] is None for row in result.values()):
        raise ValueError("A selected file is absent on both sides")
    if not any(row["before"] != row["after"] for row in result.values()):
        raise ValueError("Include at least one file with a visible change")
    return result

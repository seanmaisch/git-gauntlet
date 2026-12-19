"""Check private source citations and observed command receipts. Never run supplied commands."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import profile_store
import review
import scope
from scope import _require as require


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _target(pins, row):
    pin = pins.get(row["repo"])
    require(pin and type(row["number"]) is int and row["number"] == pin["number"]
            and row["tree"] in ("merge_base", "head"), "Evidence outside pinned PR or side")
    return pin


def _renames(root, pin):
    changes = scope._git(root, "diff", "--no-ext-diff", "--no-textconv", "--find-renames",
                         "--name-status", "-z", pin["merge_base"], pin["head"], "--")
    fields = iter(changes.rstrip("\0").split("\0") if changes else [])
    pairs = {}
    for status in fields:
        path = next(fields)
        if status.startswith("R"):
            other = next(fields)
            pairs[path] = other
            pairs[other] = path
    return pairs


def _changed(root, pin, tree, path, start, end, renames):
    if path not in pin["paths"]:
        return False, False
    # Restrict to the file and its rename partner. Without the other path,
    # a rename would look like a complete deletion and unrelated addition.
    partner = renames.get(path)
    paths = [path, partner] if partner else [path]
    diff = scope._git(root, "diff", "--no-ext-diff", "--no-textconv", "--find-renames",
                      "--no-color", "--unified=0", pin["merge_base"], pin["head"],
                      "--", *paths, raw=True)
    for hunk in re.finditer(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", diff, re.M):
        pos = 3 if tree == "head" else 1
        first = int(hunk[pos])
        size = int(hunk[pos + 1] or 1)
        if size and first <= end and first + size > start:
            eligible = start == end and not (partner and tree == "merge_base")
            return True, eligible
    return False, False


def _anchor(run, pin, row, roots):
    repo, tree, path = row["repo"], row["tree"], row["path"]
    start, end, quote = row["start"], row["end"], row["quote"]
    require(type(start) is type(end) is int and 0 < start <= end < start + 40
            and isinstance(quote, str) and quote.strip() and len(quote) <= 8192,
            "Cite 1–40 nonempty source lines within 8192 characters")
    require(isinstance(path, str) and path.isprintable() and "\\" not in path
            and not any(p in {"", ".", ".."} for p in path.split("/")),
            "Require a literal relative source path")
    if repo not in roots:
        root = Path(profile_store.approved(profile_store.load(run["profile"]), repo)["path"])
        profile_store.require_scope(run["profile"], repo, root, pin["viewer"])
        base, paths, _ = scope._compare(root, pin["base"], pin["head"])
        require(base == pin["merge_base"] and paths == pin["paths"], "Local Git scope mismatch")
        roots[repo] = (root, _renames(root, pin))
    root, renames = roots[repo]
    entry = scope._git(root, "ls-tree", "-lz", "--full-tree", pin[tree], "--", path)
    header, _, name = entry.partition("\t")
    require(name == path + "\0", "Source path missing at pinned revision")
    mode, kind, oid, size = header.split()
    require(mode in ("100644", "100755") and kind == "blob" and int(size) <= 2 * 1024 * 1024,
            "Use a regular text blob of at most 2 MiB")
    blob = scope._git(root, "cat-file", "blob", oid, raw=True)
    require(b"\0" not in blob, "Cannot verify a binary citation")
    lines = blob.removesuffix(b"\n").split(b"\n")
    require(end <= len(lines) and quote.encode() == b"\n".join(
        line.removesuffix(b"\r") for line in lines[start-1:end]),
        "Line range or quotation differs from pinned source. Reinvestigate")
    changed, eligible = _changed(root, pin, tree, path, start, end, renames)
    return dict(repo=repo, number=pin["number"], tree=tree, path=path, start=start, end=end,
                sha256=_hash(quote), changed=changed, inline_eligible=eligible)


# Count executed tests, excluding skips when the runner includes them in its total.
_EMPTY = re.compile(r"\b(?:0 (?:examples?|tests?(?! failed)|pass(?:ed|ing)?|runs?)|"
                    r"no (?:tests?|test files)|collected 0 items?|tests? run:\s*0|"
                    r"(?:tests|test files)\s*:?\s*0)\b", re.I)
_CONFLICT = re.compile(r"\ball tests? (?:have been |were )?skipped\b|"
                       r"\b[1-9]\d* (?:tests? )?(?:failed|failures?|errors?|failing)\b|"
                       r"\b(?:failures?|errors?)\s*[=:]\s*[1-9]\d*\b", re.I)


def _consistent(output, count):
    text = re.sub(r"\x1b\[[0-9;]*m", "", output)
    if not count or not text.strip() or _EMPTY.search(text) or _CONFLICT.search(text):
        return False
    skips = sum(map(int, re.findall(r"\bskipped=(\d+)", text)))
    for ran in re.findall(r"^\s*Ran (\d+) tests?\b", text, re.I | re.M):
        if int(ran) - skips != count:
            return False
    for total, rest in re.findall(r"^\s*(\d+) (?:examples?|runs?)\b(.*)$", text, re.I | re.M):
        ignored = sum(map(int, re.findall(r"(\d+) (?:skips?|pending)\b", rest, re.I)))
        if int(total) - ignored != count:
            return False
    for passed in re.findall(r"\b(\d+) (?:passed|passing)\b", text, re.I):
        if int(passed) != count:
            return False
    for stats, total in re.findall(r"^\s*Tests:[ \t]*(.*?)(\d{1,9}) total\b", text, re.I | re.M):
        ignored = sum(map(int, re.findall(r"(\d+) (?:skipped|todo|pending)\b", stats)))
        if int(total) - ignored != count:
            return False
    return True


def _receipt(pins, row):
    pin = _target(pins, row)
    kind, output, code, count = row["kind"], row["output"], row["exit"], row.get("count")
    require(kind in ("tests", "build", "static") and type(code) is int
            and isinstance(row["command"], str) and row["command"].strip()
            and isinstance(output, str) and _hash(output) == row["sha256"],
            "Supply the observed command, exit code, sanitized output and matching SHA-256")
    result = "failed" if code else "passed"
    if kind == "tests":
        require(count is None or (type(count) is int and count >= 0),
                "Supply tests actually executed, or null")
        if not code and not _consistent(output, count):
            result = "unverified"
    else:
        require(count is None, "Only test runs have a test count")
    return dict(repo=pin["repo"], number=pin["number"], tree=row["tree"], kind=kind,
                command_sha256=_hash(row["command"]), sha256=row["sha256"], exit=code,
                count=count, result=result)


def record(run, row):
    """The Chief registers a witnessed check. Never run commands or retain their text."""
    require(run["phase"] in ("analysis", "challenge", "checking") and row["run"] == run["id"],
            "Record this run's checks after the announcement and before verification")
    pins = {p["repo"]: p for p in run["pins"]}
    pin = _target(pins, row)
    require(set(row) - {"count"} == {"run", "repo", "number", "commit", "tree", "kind", "command",
                                     "exit", "output", "sha256", "reviewer", "workspace"},
            "Supply one observed check without additional claims")
    reviewer, workspace = row["reviewer"], row["workspace"]
    require(reviewer == "chief" or run["jobs"].get(reviewer, {}).get("state") == "reported",
            "Use the Chief or a completed reviewer's ID")
    require(pin[row["tree"]] == row["commit"] and re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", workspace),
            "Use the exact pinned commit and an opaque workspace label")
    item = _receipt(pins, row)
    item.update(reviewer=reviewer, workspace_sha256=_hash(workspace), commit=row["commit"])
    history = run.setdefault("executions", [])
    for old in history:
        if old["workspace_sha256"] == item["workspace_sha256"]:
            require(all(old[k] == item[k] for k in ("repo", "number", "tree", "commit")),
                    "Use a separate isolated workspace for each pinned source")
    item["execution_id"] = review.digest([run["id"], run["revision"], len(history), item])
    history.append(item)
    return item


def _checks(run, claimed):
    records = run.get("executions", [])
    require(review.digest(records) == review.digest(claimed),
            "Include every recorded receipt exactly once, unchanged, in execution order")
    for i, record in enumerate(records):
        fields = {k: v for k, v in record.items() if k != "execution_id"}
        require(record["execution_id"] == review.digest([run["id"], run["revision"], i, fields]),
                "Execution receipt differs from this run")
    return records


def raised_by(run, item):
    """Validate the Chief's attribution against this run, preserving the stated order."""
    roles = item.get("raised_by")
    require(isinstance(roles, list) and roles
            and all(isinstance(role, str) and role and
                    (role == "chief" or run["jobs"].get(role, {}).get("state") == "reported")
                    for role in roles)
            and len(set(roles)) == len(roles),
            "Supply distinct raised_by role IDs from the reports or chief for a direct discovery")
    return list(roles)


def verify_evidence(run, packet):
    """Retain verified coordinates, role IDs and check metadata, never raw source or logs."""
    try:
        require(set(packet) == {"revision", "findings", "checks"}
                and packet["revision"] == run["revision"]
                and type(packet["findings"]) is list and type(packet["checks"]) is list,
                "Declare revision, findings and checks explicitly for this run")
        pins = {p["repo"]: p for p in run["pins"]}
        seen, findings, roots = set(), [], {}

        def anchor(row):
            return _anchor(run, _target(pins, row), row, roots)

        for row in packet["findings"]:
            key = row["id"]
            require(re.fullmatch(r"F[1-9][0-9]{0,7}", key) and key not in seen,
                    "Use unique stable finding IDs F1, F2, ...")
            seen.add(key)
            reporters = raised_by(run, row) if row["inline"] or "raised_by" in row else None
            item = anchor(row)
            require(type(row["inline"]) is bool and (not row["inline"] or item["inline_eligible"]),
                    "Inline citation needs a changed single line on the correct side")
            require(type(row.get("support", [])) is list, "Supply supporting citations as a list")
            item.update(id=key, inline=row["inline"], support=[anchor(x) for x in row.get("support", [])])
            if reporters:
                item["raised_by"] = reporters
            findings.append(item)
        return dict(revision=packet["revision"], findings=findings,
                    checks=_checks(run, packet["checks"]))
    except (AttributeError, TypeError, KeyError, UnicodeError, StopIteration,
            subprocess.TimeoutExpired) as exc:
        raise ValueError("Malformed or unavailable evidence. Reinvestigate before verifying") from exc


def inline_finding(summary, pin, comment):
    """Two findings may share a coordinate. Resolve only the specified primary finding."""
    if type(comment.get("line")) is not int:
        return None
    for item in summary["findings"]:
        if (item["id"] == comment.get("finding")
                and item["repo"] == pin["repo"] and item["number"] == pin["number"]
                and item["inline"] and item["inline_eligible"] and item["path"] == comment["path"]
                and item["start"] == item["end"] == comment["line"]
                and comment["side"] == {"head": "RIGHT", "merge_base": "LEFT"}[item["tree"]]):
            return item
    return None


def permits_inline(summary, pin, comment):
    """A verified primary coordinate is necessary, never sufficient, to publish."""
    return inline_finding(summary, pin, comment) is not None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=["record", "checks"])
    parser.add_argument("run")
    args = parser.parse_args()
    try:
        row = json.load(sys.stdin) if args.op == "record" else None
        with review.locked():
            path = review.filename(args.run)
            run = review.read(path)
            require(run["id"] == args.run and run["phase"] in ("analysis", "challenge", "checking", "verified"),
                    "Wait for the independent completion announcement")
            review.fresh(run, run["pins"])
            if args.op == "record":
                result = record(run, row)
                review.save(path, run)
            else:
                result = run.get("executions", [])
            print(json.dumps(result, indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

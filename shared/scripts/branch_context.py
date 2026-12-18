"""Local branch tips for investigation. A ref is a lead, never a review pin."""
import re

from profile_scan import SHA, SENSITIVE, git


MAX_CANDIDATES = 10
ORIGIN = "refs/remotes/origin/"
SAFE_REF = re.compile(r"refs/(?:heads|remotes/origin)/[A-Za-z0-9_][A-Za-z0-9_./-]{0,119}")
PRIVATE = re.compile(r"[a-z0-9]{32}|(?:password|secret|token|api[_-]?key)[-_/]", re.I)


def discover(path, rev):
    """Read only local refs in the approved checkout. Never infer a default by name."""
    result = {"default": None, "candidates": [], "omitted": 0, "issues": []}
    try:
        refs = git(path, "for-each-ref", "--sort=refname", "--sort=-committerdate",
                   "--format=%(refname)%00%(objectname)%00%(objecttype)%00%(symref)",
                   "refs/heads/", ORIGIN, limit=8 << 20)
    except ValueError:
        result["issues"].append("Local branch metadata unavailable or too large. Verify the relevant refs separately.")
        return result

    default_ref = None
    tips = {}
    skipped = False
    for line in refs.split("\n"):
        if not line:
            continue
        ref, sha, kind, target = line.split("\0")
        if ref == ORIGIN + "HEAD":
            if target.startswith(ORIGIN):
                default_ref = target
            continue
        if (target or kind != "commit" or not SHA.fullmatch(sha)
                or not SAFE_REF.fullmatch(ref) or SENSITIVE.search(ref) or PRIVATE.search(ref)):
            skipped = True
            continue
        tips[ref] = sha

    seen = {rev}
    if default_ref in tips:
        result["default"] = {"ref": default_ref, "rev": tips[default_ref]}
        seen.add(tips[default_ref])
    else:
        result["issues"].append("No usable local origin/HEAD. Verify the default branch with the repository owner or host.")
    if skipped:
        result["issues"].append("Some local refs were unsuitable for display. Verify relevant branch tips separately.")

    # Git applies the last sort key first. Preserve that order after deduplication.
    for ref, sha in tips.items():
        if sha in seen:
            continue
        seen.add(sha)
        if len(result["candidates"]) < MAX_CANDIDATES:
            result["candidates"].append({"ref": ref, "rev": sha})
        else:
            result["omitted"] += 1
    return result

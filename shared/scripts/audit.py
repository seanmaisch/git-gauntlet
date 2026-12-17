"""Local maintenance hints for one approved target and explicitly selected verified reviews."""
from collections import Counter, defaultdict
from datetime import datetime

import guidance
import incident
import learning
import profile_store as store
import rules


def _age(approved, now):
    try:
        days = (now - datetime.fromisoformat(approved)).days
        return days if days >= 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def _usage(report, index, repo, run):
    # Count an assignment once per role, even if several attempts were needed.
    obligations = defaultdict(list)
    for row in run["obligations"].values():
        if row["repo"] in (repo, "linked"):
            obligations[row["role"]].append(row["status"])
    for role, job in run["jobs"].items():
        if role in obligations and job["state"] in ("reported", "waived"):
            counts = report["roles"].setdefault(role, dict(reported=0, waived=0))
            counts[job["state"]] += 1
    for field in ("guidance", "deferred_guidance"):
        for ref in run["plan"].get(field, ()):
            if ref["repo"] != repo:
                continue
            deferred = field == "deferred_guidance"
            roles = [ref["role"]] if deferred else ref["roles"]
            row = index.get((ref["source"], ref["id"], ref.get("digest")))
            if not row:
                key = "unattributed_deferred" if deferred else "unmatched_assignments"
                report[key] += len(roles)
                continue
            counts = row["usage"]
            if deferred:
                counts["deferred"] += 1
                continue
            for role in roles:
                counts["planned"] += 1
                job = run["jobs"][role]
                if not any(a.get("handle") for a in job["attempts"]):
                    continue
                counts["dispatched"] += 1
                if job["state"] == "reported" and job.get("assignment"):
                    counts["reported"] += 1
                    if set(obligations[role]) == {"verified"}:
                        counts["covered"] += 1


def report(profile_name, repo, runs=(), days=180):
    if type(days) is not int or days < 1:
        raise ValueError("Choose a positive age in days")
    repo = store.key(repo)
    profile = store.load(profile_name)
    entry = store.approved(profile, repo)
    scan = entry.get("scan", {})
    stack = {key.casefold() for key in scan.get("languages", {})}
    stack.update(k.casefold() for deps in scan.get("packages", {}).values() for k in deps)
    now = datetime.fromisoformat(store.now())
    ids, questions, overlaps = defaultdict(list), defaultdict(list), defaultdict(list)
    index, causes = {}, Counter()
    for source, _, items in guidance.sources(profile, {"repo": repo}, []):
        for item in items:
            rule = rules.validate(item)
            ident = rule["id"]
            private = source == "personal"
            meta = entry["learning"][ident] if private else entry["sources"][source]
            age = _age(meta.get("approved"), now)
            flags = []
            if age is None or age >= days:
                flags.append("recheck-approval-age")
            if private and meta.get("rev") != scan.get("rev"):
                flags.append("recheck-revision")
            names = rule["match"].get("technologies", [])
            if names and stack.isdisjoint(name.casefold() for name in names):
                flags.append("technology-unconfirmed")
            digest = guidance.digest(rule)
            row = dict(source=source, id=ident, version=rule["version"], status=rule["status"],
                       digest=digest, age_days=age, flags=flags,
                       usage=dict(planned=0, dispatched=0, reported=0, covered=0, deferred=0))
            index[source, ident, digest] = row
            label = f"{source}/{ident}"
            ids[ident].append(label)
            if rule.get("replaces"):
                row["replaces"] = rule["replaces"]
            if rule["status"] != "active":
                continue
            if private and meta.get("kind") == "miss" and meta.get("cause") in learning.CAUSES:
                causes[meta["cause"]] += 1
            questions[" ".join(rule["question"].casefold().split())].append(label)
            # Cheap candidate groups, not an exhaustive intersection of glob patterns.
            for role in rule["reviewers"]:
                for dimension, values in rule["match"].items():
                    for v in values:
                        key = (role, dimension, v.casefold() if dimension == "technologies" else v)
                        overlaps[key].append(label)

    rows = {f"{r['source']}/{r['id']}": r for r in index.values()}
    for row in rows.values():
        if "replaces" in row:
            target = rows.get(row["source"] + "/" + row["replaces"])
            if not target:
                row["flags"].append("missing-predecessor")
            elif row["status"] == target["status"] == "active":
                target["flags"].append("active-predecessor")
    groups = []
    for members in ids.values():
        if len({rows[m]["digest"] for m in members}) > 1:
            groups.append(dict(issue="divergent-id", members=members))
    for issue, buckets in (("duplicate-question", questions), ("possible-overlap", overlaps)):
        for members in sorted({tuple(g) for g in buckets.values() if len(g) > 1}):
            groups.append(dict(issue=issue, members=list(members)))
    runs = list(dict.fromkeys(runs))
    result = dict(days=days, rules=list(rows.values()), groups=groups, runs=len(runs),
                  private_misses_by_cause=dict(causes), roles={}, unmatched_assignments=0,
                  unattributed_deferred=0,
                  note="Inspect flagged scopes and evidence before proposing changes. "
                       "Shared age measures connection age. Overlap requires human review. "
                       "Coverage counts reported assignments with all applicable obligations verified. "
                       "Role activity cannot establish responsibility or effectiveness.")
    for ident in runs:
        _usage(result, index, repo, incident.verified_run(profile_name, repo, ident))
    for row in rows.values():
        if runs and row["status"] == "active" and not row["usage"]["dispatched"]:
            row["flags"].append("no-dispatch-in-sample")
    return result

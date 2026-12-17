"""Bind relevant questions to assignments without passing incident history to workers."""

import hashlib
import json

import profile_store
import rules


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def connections(profile, pin, pins):
    """Shared sources only. Never activate a reviewed patch, including a linked patch."""
    import knowledge_source
    from knowledge import selected
    from pathlib import Path

    entry = profile_store.approved(profile, pin["repo"])
    for name, link in sorted(entry.get("sources", {}).items()):
        path = Path(link["path"])
        for target in pins:
            local = profile_store.approved(profile, target["repo"])
            if target["repo"] == link["origin"] or str(path) == local["path"]:
                knowledge_source.check_base(path, link["commit"], target["base"])
        doc = knowledge_source.read(path, link["commit"], link["level"])
        if digest(doc) != link["digest"]:
            raise ValueError("Trusted content changed. Verify and reconnect the source")
        yield name, link, selected(doc, link["level"], link["domain"])


def sources(profile, pin, pins, snapshots=None):
    entry = profile_store.approved(profile, pin["repo"])
    yield "personal", None, [v["rule"] for v in entry.get("learning", {}).values()]
    if not entry.get("sources"):
        return
    for name, link, items in connections(profile, pin, pins):
        if snapshots is not None:
            snapshots.append(dict(repo=pin["repo"], source=name, **{
                key: link[key] for key in ("origin", "commit", "level", "domain", "digest")}))
        yield name, link["commit"], items


def prepare(profile, pins, signals, plan):
    data = profile_store.load(profile)
    selected, snapshots, deferred = [], [], []
    counts = {}
    for pin in pins:
        for source, commit, items in sources(data, pin, pins, snapshots):
            for raw in items:
                rule = rules.validate(raw)
                if rule["status"] != "active" or not rules.matches(
                        rule, pin["paths"], signals, list(plan["technologies"].values())):
                    continue
                roles = [r for r in rule["reviewers"] if not r.startswith("tech-") or r in plan["technologies"]]
                if not roles:
                    continue
                # Bound automatic additions to each brief and make excess visible to the Chief.
                accepted = []
                for role in roles:
                    if counts.get(role, 0) >= 8:
                        deferred.append(dict(repo=pin["repo"], source=source, id=rule["id"], role=role,
                                             digest=digest(rule), commit=commit, version=rule["version"]))
                        continue
                    counts[role] = counts.get(role, 0) + 1
                    accepted.append(role)
                    if role not in plan["reviewers"]:
                        plan["reviewers"].append(role)
                        plan["reasons"][role] = ["applicable investigation question"]
                if accepted:
                    selected.append(dict(repo=pin["repo"], source=source, commit=commit,
                                         id=rule["id"], version=rule["version"], roles=accepted, digest=digest(rule)))
    if deferred:
        plan["deferred_guidance"] = deferred
    if snapshots:
        plan["knowledge_sources"] = snapshots
    if selected:
        plan["guidance"] = selected


def questions(run, role):
    wanted = [ref for ref in run["plan"].get("guidance", []) if role in ref["roles"]]
    if not wanted:
        return []
    data = profile_store.load(run["profile"])
    relevant = {ref["repo"] for ref in wanted}
    found = {(pin["repo"], source, commit, digest(rules.validate(raw))): raw
             for pin in run["pins"] if pin["repo"] in relevant
             for source, commit, items in sources(data, pin, run["pins"]) for raw in items}
    result = []
    for ref in wanted:
        raw = found.get((ref["repo"], ref["source"], ref["commit"], ref["digest"]))
        if raw is None:
            raise ValueError("Approved guidance changed. Replan this review before dispatch")
        question = rules.validate(raw)["question"]
        if len(run["pins"]) > 1:
            question = f'[{ref["repo"]}] {question}'
        if question not in result:
            result.append(question)
    return result

"""Prepare a knowledge change locally. Never copy the private incident record."""
from difflib import unified_diff
import json

import knowledge_source
import profile_store as store
import rules


def _lines(item):
    if item is None:
        return []
    return (json.dumps(item, sort_keys=True, indent=2, ensure_ascii=False) + "\n").splitlines(True)


def prepare(profile, repo, source_id, rule_id):
    """Return a private preview and the replacement manifest for this destination only."""
    from guidance import digest

    entry = store.approved(profile, repo)
    source = entry.get("sources", {}).get(source_id)
    record = entry.get("learning", {}).get(rule_id)
    if not source or not record:
        raise ValueError("Choose a connected source and an approved rule from this repository")
    rule = rules.validate(record["rule"])
    if rule["id"] != rule_id or record.get("replay") != "passed" or rule["status"] != "active":
        raise ValueError("Propose only active rules with a passing replay")
    level, domain = source["level"], source.get("domain")
    origin = store.key(source["origin"])
    if level == "repository" and origin != store.key(repo):
        raise ValueError("Repository guidance must target the approved repository")
    row = dict(scope=level, rule=rule)
    if level == "domain":
        if not isinstance(domain, str) or not store.SLUG.fullmatch(domain):
            raise ValueError("Select one approved domain")
        row["domain"] = domain
    elif domain is not None:
        raise ValueError("Unexpected domain for this source")

    current = knowledge_source.read(source["path"], source["commit"], level)
    if digest(current) != source["digest"]:
        raise ValueError("Source changed. Reconfirm the pinned manifest")
    items = list(current["rules"])
    if "replaces" in rule:
        prior = next((v for v in items if v["rule"]["id"] == rule["replaces"]), None)
        if not prior or prior["scope"] != level or prior.get("domain") != domain:
            raise ValueError("Replacement must refer to a rule in the same scope")
    previous = None
    for i, old in enumerate(items):
        existing = old["rule"]
        if existing["id"] != rule_id:
            continue
        if old["scope"] != level or old.get("domain") != domain:
            raise ValueError("Rule ID already used in another scope")
        if existing == rule:
            raise ValueError("Identical rule already present")
        if rule["version"] <= existing["version"]:
            raise ValueError("Use a newer version for a changed rule")
        previous, items[i] = old, row
        break
    else:
        items.append(row)
    manifest = knowledge_source.validate(dict(current, rules=items), level)

    # Diff only the selected row. Adjacent rules may belong to other domains.
    filename = knowledge_source.location(level)
    diff = "".join(unified_diff(_lines(previous), _lines(row), "a/" + filename, "b/" + filename))
    title = f"{'Update' if previous else 'Add'} {level} review rule {rule_id} v{rule['version']}"
    body = ("## Proposed investigation\n\n"
            "Check the applicability, safeguards and reviewer assignments below. "
            "This question requires independent verification on each change.\n\n"
            "```json\n" + "".join(_lines(row)) + "```\n\n"
            "## Validation\n\n"
            "A private replay was recorded as passing. Before merging, confirm the intended "
            "scope and test a supported failure and a protected implementation.")
    return dict(origin=origin, filename=filename, commit=source["commit"], level=level, domain=domain,
                source_id=source_id, rule_id=rule_id, version=rule["version"],
                manifest=manifest, title=title, body=body, diff=diff,
                instruction="Private preview. Keep the full manifest at its intended destination only. "
                            "The diff displays one rule. Check for sensitive details, verify the base "
                            "commit and obtain explicit approval before any write or publication.")

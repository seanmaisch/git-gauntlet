"""Preview, confirm or remove a private investigation rule. No external writes."""
import argparse
import json
import subprocess
import sys

import incident
import profile_store as store
import review
import rules
from review import check


KINDS = ("miss", "false-positive", "recommendation", "correction", "execution", "success", "historical-defect")
CAUSES = ("knowledge", "business-rule", "coverage", "investigation", "reasoning", "synthesis",
          "verification", "false-positive", "execution", "unavailable-evidence", "effective-check")
REQUIRED = {"kind", "cause", "summary", "evidence", "replay", "rule"}


def preview(profile, repo, item):
    """Bind the consent request to the exact scope, prior lesson and observed commits."""
    check(isinstance(item, dict) and REQUIRED <= item.keys() <= REQUIRED | {
        "run", "original", "fix", "finding", "reproduction", "trial"
    }, "Check learning fields and include evidence, replay and a rule")
    before = store.load(profile)
    store.require_ready(profile, [repo])
    entry = store.approved(before, repo)
    rule = rules.validate(item["rule"])
    current = entry.get("learning", {}).get(rule["id"])
    expected = 1 if not current else current["rule"]["version"] + 1
    check(rule["version"] == expected, f"Expected rule version {expected}")
    check(item["kind"] in KINDS and item["cause"] in CAUSES, "Choose a documented outcome and cause")
    check(item["replay"] in ("passed", "failed", "unavailable"), "Record the actual replay outcome")
    check(rule["status"] != "active" or (item["replay"] == "passed" and item.get("trial")),
          "Keep untested or failed rules inactive")
    historical = item["kind"] == "historical-defect"
    check(historical or item.get("run"), "Attribution requires a verified original review")
    check(historical or item.get("reproduction"), "Explain what was observable at the reviewed revision")
    check(item["kind"] != "false-positive" or "finding" in item, "Identify the finding being corrected")
    notes = {k: rules.text(item[k]) for k in ("evidence", "summary", "reproduction", "trial") if k in item}
    info = incident.inspect_incident(profile, repo, item.get("fix"), item.get("original"), item.get("run"))
    pins = {k: {name: info[k][name] for name in ("number", "base", "merge_base", "head", "merge_commit", "reported_base") if name in info[k]}
            for k in ("original", "fix", "reviewed") if k in info}
    check(pins, "Need an observed PR or reviewed revision")
    if rule["status"] == "active":
        check(all(not info[k].get("gap") for k in pins if k != "original" or "reviewed" not in pins),
              "Recover the historical comparison or keep this rule inactive")
    if "finding" in item:
        prior = incident.verified_run(profile, repo, item["run"])
        check(any(row["repo"] == repo and row["id"] == item["finding"]
                  for row in prior["evidence"]["findings"]), "No such verified finding for this PR")
        notes["finding"] = item["finding"]
    record = dict(schema=1, rule=rule, kind=item["kind"], cause=item["cause"], replay=item["replay"],
                  run=item.get("run"), rev=entry["scan"]["rev"], pins=pins, **notes)
    token = review.digest([profile, before["salt"], repo, entry["path"], current, record])
    return dict(profile=profile, repo=repo, record=record, fingerprint=token), before


def save(profile, repo, item, fingerprint, confirmed):
    check(confirmed and fingerprint, "Show the preview and get explicit approval first")
    proposed, before = preview(profile, repo, item)
    check(proposed["fingerprint"] == fingerprint, "Changed preview, scope or evidence. Obtain new approval")
    record = proposed["record"]
    key = record["rule"]["id"]
    with store.edit(profile) as data:
        check(data == before, "Profile changed. Preview again")
        store.approved(data, repo).setdefault("learning", {})[key] = dict(record, approved=store.now())
    return dict(saved=key, version=record["rule"]["version"], status=record["rule"]["status"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile")
    parser.add_argument("repo", type=store.key)
    sub = parser.add_subparsers(dest="op", required=True)
    sub.add_parser("list")
    sub.add_parser("preview")
    writing = sub.add_parser("save")
    writing.add_argument("--fingerprint", required=True)
    removing = sub.add_parser("forget")
    removing.add_argument("id")
    for p in (writing, removing):
        p.add_argument("--confirmed", required=True, action="store_true")
    a = parser.parse_args()
    try:
        if a.op == "list":
            result = store.approved(store.load(a.profile), a.repo).get("learning", {})
        elif a.op == "forget":
            with store.edit(a.profile) as data:
                del store.approved(data, a.repo)["learning"][a.id]
            result = dict(forgotten=a.id)
        else:
            item = rules.parse(sys.stdin.buffer.read(rules.MAX_BYTES + 1))
            if a.op == "preview":
                result = preview(a.profile, a.repo, item)[0]
            else:
                result = save(a.profile, a.repo, item, a.fingerprint, a.confirmed)
        print(json.dumps(result, indent=2))
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, TypeError, AttributeError, KeyError, subprocess.TimeoutExpired):
        parser.error("Check approved scope, evidence, rule ID and input fields")


if __name__ == "__main__":
    main()

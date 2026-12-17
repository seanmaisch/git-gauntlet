"""Compare successive private reviews. A previous verdict never grants coverage or approval."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import evidence
import profile_store
import review
from review import check
import scope


def index(run):
    # No directory scan or cross-profile search. No PR names in filenames.
    targets = sorted((p["url"], p["viewer"]) for p in run["pins"])
    identity = [run["profile"], run.get("profile_instance"), targets]
    return review.home() / ("latest-" + review.digest(identity) + ".json")


def remember(run):
    check(run["phase"] == "verified", "Only verified reviews can be revisited")
    review.save(index(run), run["id"])


def latest(run):
    path = index(run)
    if path.exists():
        ident = review.read(path)
        if ident != run["id"] and review.filename(ident).is_file():
            return ident
    return None


def compare(run, old):
    check(run["id"] != old["id"] and old.get("schema") == run.get("schema") == 2
          and old["phase"] == "verified" and old["revision"] == review.digest(old["pins"])
          and old["evidence"]["revision"] == old["revision"] and index(run) == index(old),
          "Require a verified review in this profile instance for exactly these PRs and account")
    review.validate_pins(run["profile"], run["pins"])
    previous = {p["url"]: p for p in old["pins"]}
    changes = {}
    for p in run["pins"]:
        earlier = previous[p["url"]]
        for key in ("base", "base_ref", "merge_base", "head_repo", "head_ref", "requirements_sha256"):
            check(earlier[key] == p[key], f"{key} changed. Start a fresh investigation")
        path = Path(profile_store.approved(profile_store.load(run["profile"]), p["repo"])["path"])
        profile_store.require_scope(run["profile"], p["repo"], path, p["viewer"])
        try:
            ancestor, paths, _ = scope._compare(path, earlier["head"], p["head"])
        except (ValueError, OSError, subprocess.TimeoutExpired):
            raise ValueError("Cannot verify prior history. Start a fresh investigation") from None
        check(ancestor == earlier["head"], "Rewritten history. Start a fresh investigation")
        changes[p["repo"]] = dict(before=earlier["head"], after=p["head"], paths=paths)
    return changes


def attach(run, previous):
    check(run["phase"] == "independent" and not run.get("previous")
          and not any(j["attempts"] for j in run["jobs"].values()), "Choose a prior run before dispatch")
    old = review.read(review.filename(previous))
    check(old["id"] == previous, "Wrong prior run")
    changes = compare(run, old)
    run["previous"] = previous
    # Keep old reports, draft text, reservations and verdicts out of the new assignment.
    run["prior_revision"] = old["revision"]
    return changes


def prior_findings(run):
    check(run["phase"] in ("analysis", "checking", "verified") and run.get("previous"),
          "Wait until independent completion has been announced")
    old = review.read(review.filename(run["previous"]))
    check(index(old) == index(run) and old["id"] == run["previous"]
          and old["phase"] == "verified" and old["revision"] == review.digest(old["pins"])
          and old["revision"] == run["prior_revision"] == old["evidence"]["revision"],
          "Prior evidence unavailable. Start a fresh investigation")
    pins = {p["repo"]: p for p in old["pins"]}
    confirmed = [dict(f, origin=dict(run=old["id"], revision=old["revision"],
                                     commit=pins[f["repo"]][f["tree"]]))
                 for f in old["evidence"]["findings"]]
    return confirmed + old["evidence"].get("unverified", [])


CLOSED = ("resolved", "superseded")
STATUSES = CLOSED + ("outstanding", "partial", "unverified")


def _proof(run, rows):
    return review.digest([run["id"], run["revision"], run["previous"], run["prior_revision"], rows])


def resolve(run, rows):
    """Validate transient citations before saving dispositions. Never store the supplied quotes."""
    check(run["phase"] == "checking", "Finish follow-up reviewers first")
    prior = {f["id"]: f for f in prior_findings(run)}
    check(isinstance(rows, dict) and set(rows) == set(prior),
          "Account for every prior ID, including unresolved ones")
    pins = {p["repo"]: p for p in run["pins"]}
    decisions, roots = {}, {}
    for ident, row in rows.items():
        status = row["status"]
        text = profile_store.clean(row["evidence"])
        check(status in STATUSES and text.isprintable() and len(text) <= 300,
              "Provide a disposition and short private explanation per prior ID")
        result = decisions[ident] = dict(status=status, evidence=text)
        if status in CLOSED:
            check(run["jobs"].get("skeptic", {}).get("state") == "reported",
                  "Have the Skeptic challenge the closure in material follow-up")
            verifier = row.get("verifier")
            check(verifier in STATUSES, "Include the Skeptic's disposition for this concern")
            result["verifier"] = verifier
            finding = prior[ident]
            pin = pins[finding["repo"]]
            for key in (["citation"] if verifier == status else ["citation", "counter"]):
                item = row.get(key)
                check(isinstance(item, dict) and item.get("repo") == pin["repo"]
                      and type(item.get("number")) is int and item["number"] == pin["number"] == finding["number"]
                      and item.get("tree") == "head", f"Require {key} on this PR's current head")
                result[key] = evidence._anchor(run, pin, item, roots)
            citation = result["citation"]
            check(citation["path"] != finding["path"] or citation["sha256"] != finding["sha256"],
                  "The unchanged original excerpt cannot establish closure. Cite the current safeguard")
            if "counter" in result:
                other = result["counter"]
                check(citation["path"] != other["path"] or citation["end"] < other["start"]
                      or other["end"] < citation["start"], "Disagreement needs separate counterevidence")
        check(set(row) == set(result), "Unexpected resolution fields")
    run.update(resolutions=decisions, resolution_digest=_proof(run, decisions))


def require_reconciled(run):
    rows = run.get("resolutions")
    check(isinstance(rows, dict) and set(rows) == {f["id"] for f in prior_findings(run)}
          and run.get("resolution_digest") == _proof(run, rows),
          "Record validated decisions on every prior concern with --resolve")


def check_continuity(run, summary):
    current = {f["id"]: (f["repo"], f["number"]) for f in summary["findings"]}
    for f in prior_findings(run):
        key = f["id"]
        status = run["resolutions"][key]["status"]
        if status in ("outstanding", "partial"):
            check(current.get(key) == (f["repo"], f["number"]),
                  "Continuing issues need current evidence on the same PR. Otherwise use unverified")
        else:
            check(key not in current, "Do not reuse a prior ID for a new issue")
        if status == "unverified":
            check(any(row["status"] in ("missing", "partial")
                      and row["repo"] in (f["repo"], "linked")
                      for row in run["obligations"].values()),
                  "Record an explicit coverage gap for the unresolved PR")
            # An old anchor remains discoverable even if earlier ledgers are later removed.
            summary.setdefault("unverified", []).append(dict(f, status="unverified", inline=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--previous", metavar="RUN")
    choice.add_argument("--prior", action="store_true")
    choice.add_argument("--resolve", action="store_true")
    args = parser.parse_args()
    try:
        with review.locked():
            path = review.filename(args.run)
            run = review.read(path)
            check(run["id"] == args.run and run.get("schema") == 2, "Use a new review run")
            review.require_instance(run)
            if args.previous:
                result = attach(run, args.previous)
                review.save(path, run)
            elif args.prior:
                result = prior_findings(run)
            elif args.resolve:
                resolve(run, json.load(sys.stdin))
                review.save(path, run)
                result = run["resolutions"]
            else:
                result = {"latest": latest(run)}
            print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

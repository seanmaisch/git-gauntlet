"""Profile commands for Git Gauntlet. See references/discovery.md."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import profile_scan as scan
import profile_store as store
from profile_store import require_ready  # Public API for direct consumers.


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile", help="Private workspace slug")
    commands = cli.add_subparsers(dest="command", required=True)

    def add(name, help_text, repo=False, confirmed=False):
        action = commands.add_parser(name, help=help_text)
        if repo:
            action.add_argument("repo", type=store.key)
        if confirmed:
            action.add_argument("--confirmed", required=True, action="store_true",
                                help="Only after explicit human approval for this operation")
        return action

    add("identity", "Read the current GitHub login only, without storing it")
    init = add("init", "Create a private workspace after confirming preferences")
    init.add_argument("--login", required=True)
    configure = add("configure", "Replace lookback, alias logins or suggestion owners", confirmed=True)
    for action in (init, configure):
        action.add_argument("--identity", action="append", help="Confirmed alternate GitHub login")
        action.add_argument("--org", action="append", help="Approved GitHub organization to suggest in")
        action.add_argument("--years", type=int)
    configure.add_argument("--clear-identities", action="store_true", help="Forget alternate logins")
    configure.add_argument("--clear-orgs", action="store_true", help="Clear suggestion scope")
    settings = add("preferences", "Set per-profile review defaults", confirmed=True)
    settings.add_argument("--mode", type=store.canonical_mode, choices=("adaptive", "full"),
                          help="Set Adaptive or Full Gauntlet review depth")
    settings.add_argument("--limit", type=store.reviewer_limit, metavar="auto|N",
                          help="Use available slots (auto) or cap simultaneous reviewers at 1–100")
    add("email", "Read a contribution email on stdin, save a salted digest", confirmed=True)
    add("clear-emails", "Forget all email digests", confirmed=True)
    add("suggest", "Read contribution metadata for one approved GitHub organization").add_argument("org")
    candidate = add("candidate", "Check a local candidate's contribution metadata only", True, True)
    candidate.add_argument("--path", required=True)
    pull = add("candidate-pr", "Check an approved PR for author or coauthor metadata", True, True)
    pull.add_argument("number", type=int)
    approve = add("approve", "Approve a specific repository and local checkout", True, True)
    approve.add_argument("--path", required=True)
    approve.add_argument("--relationship", default="standalone")
    add("status", "List scope and outstanding discovery areas")
    add("context", "Inspect branch tips and pinned submodules without updating the profile",
        True).add_argument("--compare", metavar="TIP_SHA", help="inspect a listed alternate tip separately")
    add("show", "Inspect evidence and lessons").add_argument("repo", nargs="?", type=store.key)
    add("scan", "Refresh Git metadata, inventory and outdated facts", True).add_argument("--rev", required=True)
    add("assess", "Record or replace factual observations from JSON stdin", True)
    add("forget-area", "Remove one discovery assessment", True, True).add_argument("area", choices=store.AREAS)
    lesson = add("lesson", "Retain a specific approved judgment from JSON stdin", True, True)
    lesson.add_argument("slug")
    add("forget-lesson", "Delete one approved lesson", True, True).add_argument("slug")
    add("forget", "Remove one repository from this workspace", True, True)
    add("reset", "Erase this profile and its retained facts and lessons", confirmed=True)
    return cli


def read_json():
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise ValueError("split input into smaller batches")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def perform(args):
    cmd = args.command
    if not store.SLUG.fullmatch(args.profile):
        raise ValueError("invalid profile slug")
    if cmd == "identity":
        return {"login": scan.github("user")["login"]}
    if cmd in ("suggest", "candidate", "candidate-pr", "status", "show", "context"):
        data = store.load(args.profile)
        if cmd == "context":
            return store.context(data, args.repo, args.compare)
        if cmd == "status":
            return store.status(data)
        if cmd == "show":
            return store.approved(data, args.repo) if args.repo else data["repos"]
        if cmd == "suggest":
            if args.org.lower() not in data["orgs"]:
                raise ValueError("unapproved suggestion scope")
            if scan.github("user")["login"].lower() != data["identities"][0]:
                raise ValueError("active GitHub identity differs from profile")
            return scan.suggestions(data, args.org.lower())
        if cmd == "candidate-pr":
            return scan.candidate_pr(data, args.repo, args.number)
        path = scan.checkout(args.path)
        rev = scan.git(path, "rev-parse", "--verify", "HEAD").strip()
        result = scan.history(data, path, rev, include_files=False)
        return {"candidate": args.repo, "contributions": result["contributions"],
                "shallow": result["shallow"], "since": result["since"]}
    with store.edit(args.profile, create=cmd == "init") as data:
        if cmd == "init":
            data.update(store.new(args.login, args.identity or [], args.org or [],
                                   args.years if args.years is not None else 5))
        elif cmd == "preferences":
            defaults = data.setdefault("preferences", {"mode": "adaptive"})
            if args.mode:
                # Keep preferences readable by 1.0 and 1.1 on rollback.
                defaults["mode"] = "comprehensive" if args.mode == "full" else args.mode
            if args.limit == "auto":
                # Earlier versions understand an absent cap, but only accept stored integers.
                defaults.pop("limit", None)
            elif args.limit is not None:
                defaults["limit"] = args.limit
        elif cmd == "reset":
            data.clear()
            return {"erased": args.profile, "review_records": "managed separately"}
        elif cmd in ("configure", "email", "clear-emails"):
            if cmd == "email":
                address = sys.stdin.readline(321).strip()
                if len(address) > 320 or not re.fullmatch(r"[^\s@]+@[^\s@]+", address):
                    raise ValueError("provide a contribution email on stdin")
                digest = scan.fingerprint(data, address)
                if digest in data["aliases"]:
                    return {"added": False}
                data["aliases"].append(digest)
            elif cmd == "clear-emails":
                data["aliases"].clear()
            else:
                if args.clear_orgs or args.clear_identities:
                    if args.org or args.identity:
                        raise ValueError("supply replacement values or clear an existing list")
                    if args.clear_orgs:
                        args.org = []
                    if args.clear_identities:
                        args.identity = []
                if args.org is not None:
                    data["orgs"] = store.handles(args.org)
                if args.years is not None:
                    if not 1 <= args.years <= 100:
                        raise ValueError("lookback must be 1–100 years")
                    data["years"] = args.years
                if args.identity is not None:
                    data["identities"] = store.handles([data["identities"][0], *args.identity])
                if args.identity is None and args.years is None:
                    return store.status(data)
            for entry in data["repos"].values():
                entry.pop("scan", None)
                entry["areas"].clear()
        elif cmd == "approve":
            path = scan.checkout(args.path)
            home = store.location(args.profile)
            if Path(path) in home.resolve().parents:
                raise ValueError("choose a private profile directory outside the checkout")
            if args.repo in data["repos"]:
                raise ValueError("already approved, forget first to replace this checkout")
            data["repos"][args.repo] = {"path": path, "relationship": store.clean(args.relationship),
                                        "approved": scan.now(), "areas": {}, "lessons": {}}
        else:
            entry = store.approved(data, args.repo)
            if cmd == "scan":
                return store.refresh(data, args.repo, args.rev)
            if cmd == "assess":
                store.assess(data, entry, read_json())
            elif cmd == "forget":
                del data["repos"][args.repo]
            elif cmd == "forget-area":
                del entry["areas"][args.area]
            elif cmd == "lesson":
                if not store.SLUG.fullmatch(args.slug):
                    raise ValueError("use a lowercase lesson slug")
                item = read_json()
                if set(item) != {"rev", "lesson", "applies", "evidence"}:
                    raise ValueError("require rev, lesson, applies and evidence")
                if item["rev"] != entry.get("scan", {}).get("rev") or store.missing(entry):
                    raise ValueError("approve lessons only against a completed discovery revision")
                entry["lessons"][args.slug] = {
                    **{k: store.clean(v) for k, v in item.items()}, "approved": scan.now()}
            elif cmd == "forget-lesson":
                del entry["lessons"][args.slug]
        return store.status(data)


def main():
    args = parser().parse_args()
    try:
        print(json.dumps(perform(args), indent=2, sort_keys=True))
    except (ValueError, OSError, subprocess.TimeoutExpired, KeyError, TypeError) as exc:
        # Avoid echoing raw repository/identity material on malformed input.
        detail = str(exc) if type(exc) is ValueError else "check input, private files and access"
        sys.exit("Profile command failed. " + detail)


if __name__ == "__main__":
    main()

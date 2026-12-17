"""Manage explicitly trusted, local, commit-pinned knowledge. No remote writes."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from guidance import digest
import knowledge_source as source
import profile_store as store
import rules
from scope import _require as check


def selected(manifest, level, domain):
    return [row["rule"] for row in manifest["rules"]
            if row["scope"] == level and row.get("domain") == domain]


def inspect(profile, repo, ident, origin, path, commit, level, domain=None):
    entry = store.approved(profile, repo)
    check(rules._slug(ident) != "personal", "Use a distinct connection ID")
    origin = store.key(origin)
    check((level == "domain") == (domain is not None), "Only a domain connection requires --domain")
    if domain is not None:
        rules._slug(domain)
    root = Path(path).expanduser()
    check(root.is_absolute() and root.resolve(strict=True) == root, "Choose the canonical absolute checkout root")
    if level == "repository":
        check(origin == repo and entry["path"] == str(root), "Use the approved target for repository rules")
    for name, target in profile["repos"].items():
        if str(root) == target["path"]:
            check(name == origin, "The checkout belongs to another approved project")
    manifest = source.read(root, commit, level)
    conn = dict(path=str(root), origin=origin, commit=commit, level=level,
                domain=domain, digest=digest(manifest))
    prior = entry.get("sources", {}).get(ident)
    selection = selected(manifest, level, domain)
    token = digest([profile["salt"], repo, entry["path"], ident, prior, conn])
    return dict(target=repo, source=ident, previous=prior, connection=conn,
                rules=selection, fingerprint=token)


def connect(name, repo, ident, origin, path, commit, level, domain=None, fingerprint=None, confirmed=False):
    profile = store.load(name)
    packet = inspect(profile, repo, ident, origin, path, commit, level, domain)
    if not confirmed and fingerprint is None:
        return packet
    check(confirmed and fingerprint == packet["fingerprint"], "Preview this exact connection and confirm it")
    with store.edit(name) as data:
        check(data == profile, "Profile changed. Preview again")
        entry = store.approved(data, repo)
        entry.setdefault("sources", {})[ident] = dict(packet["connection"], approved=store.now())
    return dict(connected=ident, commit=commit, target=repo)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile")
    cli.add_argument("repo", type=store.key)
    sub = cli.add_subparsers(dest="op", required=True)
    sub.add_parser("list")
    audit = sub.add_parser("audit", help="Inspect overlaps, maintenance and explicitly selected review runs")
    audit.add_argument("--run", action="append", default=[])
    audit.add_argument("--days", type=int, default=180)
    sub.add_parser("show", help="Inspect rules in an approved scope").add_argument("id")
    link = sub.add_parser("connect", help="Preview first. Supply fingerprint and confirmation to trust.")
    link.add_argument("id")
    link.add_argument("--origin", required=True, type=store.key)
    link.add_argument("--path", required=True)
    link.add_argument("--commit", required=True)
    link.add_argument("--level", choices=("organization", "domain", "repository"), required=True)
    link.add_argument("--domain")
    link.add_argument("--fingerprint")
    link.add_argument("--confirmed", action="store_true")
    forget = sub.add_parser("disconnect")
    forget.add_argument("id")
    forget.add_argument("--confirmed", required=True, action="store_true")
    validate = sub.add_parser("validate", help="Check candidate JSON on stdin without connecting")
    validate.add_argument("--level", choices=("organization", "domain", "repository"), required=True)
    propose = sub.add_parser("propose", help="Prepare an offline draft from an approved private rule")
    propose.add_argument("id")
    propose.add_argument("rule")
    propose.add_argument("--manifest", action="store_true", help="Emit replacement JSON only to a private file")
    a = cli.parse_args()
    try:
        data = store.load(a.profile)
        entry = store.approved(data, a.repo)
        if a.op == "connect":
            result = connect(a.profile, a.repo, a.id, a.origin, a.path, a.commit, a.level, a.domain,
                             a.fingerprint, a.confirmed)
        elif a.op == "disconnect":
            with store.edit(a.profile) as current:
                check(current == data, "Profile changed. Confirm the current connection")
                del store.approved(current, a.repo)["sources"][a.id]
            result = dict(disconnected=a.id)
        elif a.op == "list":
            result = entry.get("sources", {})
        elif a.op == "audit":
            from audit import report
            result = report(a.profile, a.repo, runs=a.run, days=a.days)
        elif a.op == "show":
            link = entry["sources"][a.id]
            doc = source.read(link["path"], link["commit"], link["level"])
            check(digest(doc) == link["digest"], "Reconfirm this source")
            result = selected(doc, link["level"], link.get("domain"))
        elif a.op == "validate":
            doc = source.validate(rules.parse(sys.stdin.buffer.read(rules.MAX_BYTES + 1)), a.level)
            result = dict(valid=True, count=len(doc["rules"]), digest=digest(doc))
        else:
            import proposal
            result = proposal.prepare(data, a.repo, a.id, a.rule)
            manifest = result.pop("manifest")
            if a.manifest:
                sys.stdout.buffer.write(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                                                   ensure_ascii=False).encode("utf-8"))
                return
        print(json.dumps(result, indent=2))
    except ValueError as exc:
        cli.error(str(exc))
    except (TypeError, AttributeError, KeyError, OSError, subprocess.TimeoutExpired):
        cli.error("Check connection, permissions, manifest and approved local objects")


if __name__ == "__main__":
    main()

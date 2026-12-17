"""Git Gauntlet private review ledger. Keep findings out of first-pass progress."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

import assignments
import guidance
import profile_store
import roster


def check(ok, message):
    if not ok:
        raise ValueError(message)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def home():
    root = profile_store.data_root()
    for p in (root, root / "runs"):
        p.mkdir(mode=0o700, parents=True, exist_ok=True)
        check(not p.is_symlink() and p.stat().st_uid == os.getuid()
              and not (p.stat().st_mode & 0o077), "Require private directories owned by you (0700)")
    return root / "runs"


def save(path, value):
    f = tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False)
    try:
        with f:
            json.dump(value, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


@contextmanager
def locked():
    fd = os.open(home() / ".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def filename(run):
    check(re.fullmatch("[0-9a-f]{20}", run), "Invalid run identifier")
    return home() / (run + ".json")


def preview_path(target):
    return home() / ("preview-" + digest(target) + ".json")


def read(path):
    check(not path.is_symlink(), "Symlinks are not accepted")
    return json.loads(path.read_text(encoding="utf-8"))


def validate_pins(profile, pins):
    check(pins, "Pin at least one PR")
    heads = {}
    for p in pins:
        check(p["provider"] == "github" and p["state"] == "OPEN", "Require an open GitHub PR")
        repo, number = p["repo"], p["number"]
        check(repo not in heads, "Pin one head per repository in a linked review")
        check(p["url"] == f"https://github.com/{repo}/pull/{number}" and number > 0,
              "Invalid PR locator")
        check(p["relationship"] in ("contributor", "author", "independent", "unknown")
              and p["viewer"] and p["head_ref"] and p["base_ref"], "Incomplete scope")
        check(all(re.fullmatch("[0-9a-f]{40}", p[k]) for k in ("head", "merge_base", "base")),
              "Require full GitHub revision IDs")
        check(len(p["requirements_sha256"]) == 64, "Missing requirements fingerprint")
        check(isinstance(p.get("deleted"), list) and set(p["deleted"]) <= set(p["paths"]),
              "Refresh the pin with scope.py to include deleted paths")
        heads[repo] = p["head"]
    profile_store.require_ready(profile, list(heads), heads)


def instance(profile):
    # Existing profiles already have a random salt that changes on recreation.
    return digest(["profile", profile, profile_store.load(profile)["salt"]])


def require_instance(s):
    check(s.get("profile_instance") == instance(s["profile"]),
          "Old run or recreated profile. Start a new review")


def fresh(s, pins):
    require_instance(s)
    validate_pins(s["profile"], pins)
    check(digest(pins) == s["revision"],
          "Scope drift. Reassess linked changes in a new run and renew permission")


def ledger_limit(value):
    # Keep the numeric 2.1 ledger field readable. Zero is reserved for auto,
    # so an older scheduler cannot dispatch from an unfamiliar automatic run.
    limit = profile_store.reviewer_limit(value)
    return 0 if limit == "auto" else limit


def free_slots(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
        value = int(value)
    check(type(value) is int and value >= 0, "Supply a nonnegative count of free child slots")
    return value


def new(profile, pins, platform, limit=None, signals=(), technologies=(), comprehensive=False, *, available=None):
    validate_pins(profile, pins)
    if limit is None:
        limit = profile_store.load(profile).get("preferences", {}).get("limit", "auto")
    limit = ledger_limit(limit)
    capacity = None if available is None else free_slots(available)
    signals = list(signals) + (["linked"] if len(pins) > 1 else [])
    plan = roster.plan([path for pin in pins for path in pin["paths"]], signals,
                       list(technologies), comprehensive)
    guidance.prepare(profile, pins, signals, plan)
    return dict(schema=2, id=secrets.token_hex(10), profile=profile, created=now(), platform=platform,
                profile_instance=instance(profile), revision=digest(pins), pins=pins, limit=limit,
                phase="independent", capacity=capacity,
                mode="full" if comprehensive else "adaptive", plan=plan, obligations={},
                jobs={r: {"state": "waiting", "attempts": []} for r in plan["reviewers"]},
                history=[], drafts={})


def _plan(s, rows):
    check(s["phase"] == "independent" and all(not j["attempts"] for j in s["jobs"].values()),
          "Plan before dispatch. Start a new run for material scope changes")
    check(isinstance(rows, list) and rows, "Supply a list of review obligations")
    repos = {p["repo"] for p in s["pins"]}
    targets = repos | ({"linked"} if len(repos) > 1 else set())
    obligations = {}
    for row in rows:
        check(isinstance(row, dict) and set(row) == {"id", "repo", "role", "behavior"},
              "Each obligation needs id, repo, role and behavior")
        key = row["id"]
        check(isinstance(key, str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", key)
              and key not in obligations, "Supply a unique short lowercase obligation id")
        check(row["repo"] in targets and row["role"] in s["jobs"], "Unknown scope or reviewer")
        obligations[key] = dict(repo=row["repo"], role=row["role"], status="pending",
                                behavior=profile_store.clean(row["behavior"]))
    check({r["role"] for r in rows} == set(s["jobs"]), "Assign every first-pass reviewer")
    covered = {r["repo"] for r in rows}
    check(repos <= covered or "linked" in covered, "Cover every PR")
    s["obligations"] = obligations


def coverage_map(s):
    """Return the neutral map suitable for the Scout, never reasoning or evidence."""
    return [dict(id=key, repo=row["repo"], role=row["role"], behavior=row["behavior"],
                 status=row["status"]) for key, row in s["obligations"].items()]


def _gaps(s):
    return {row["role"] for row in s.get("obligations", {}).values()
            if row["status"] in ("partial", "missing")}


def _coverage(s, rows):
    check(s["phase"] in ("analysis", "checking"), "Assess coverage after the announcement or challenge")
    check(isinstance(rows, list) and rows, "Supply coverage observations")
    changes = {}
    for row in rows:
        check(isinstance(row, dict) and {"id", "status", "evidence"} <= set(row)
              and not set(row) - {"id", "status", "evidence", "excluded", "sources"},
              "Supply id, status, evidence and optional excluded")
        key = row["id"]
        check(key in s["obligations"] and key not in changes, "Unknown or repeated obligation")
        prior = s["obligations"][key]
        check(row["status"] in ("verified", "partial", "missing"), "Unknown coverage status")
        check(s["jobs"][prior["role"]]["state"] == "reported" or row["status"] == "missing",
              "Waived assignments remain missing")
        changes[key] = dict(prior, status=row["status"], evidence=profile_store.clean(row["evidence"]))
        if row["status"] == "verified":
            assignments.verify_sources(s, prior, row.get("sources"))
            changes[key]["sources"] = row["sources"]
        else:
            changes[key].pop("sources", None)
        if "excluded" in row:
            changes[key]["excluded"] = profile_store.clean(row["excluded"])
    s["obligations"].update(changes)
    s.pop("accepted_incomplete", None)
    if s["phase"] == "checking" and _gaps(s) and "scout" not in s["jobs"]:
        s["jobs"]["scout"] = {"state": "waiting", "attempts": []}
        s["phase"] = "challenge"


def running_count(s):
    return sum(j["state"] == "running" for j in s["jobs"].values())


def status(s):
    running = running_count(s)
    limit = "auto" if s["limit"] == 0 else s["limit"]
    capacity = s.get("capacity")
    # Unknown capacity permits one real launch at a time. Its accepted handle
    # unlocks the next probe immediately, without waiting for completion.
    room = 1 if capacity is None else capacity - running
    if limit != "auto":
        room = min(room, limit - running)
    queue = [r for r, j in s["jobs"].items() if j["state"] == "waiting"]
    blocked = not s.get("obligations") or any(j["state"] == "blocked" for j in s["jobs"].values())
    gaps = _gaps(s)
    unexamined = (s.get("profile_instance") and s["phase"] in ("checking", "verified")
                  and assignments.unseen(s))
    return dict(run=s["id"], revision=s["revision"], phase=s["phase"], mode=profile_store.canonical_mode(s["mode"]),
                jobs={r: j["state"] for r, j in s["jobs"].items()},
                concurrency=dict(limit=limit, capacity=capacity, running=running),
                next=queue[:max(room, 0)] if not blocked and s["phase"] in ("independent", "challenge") else [],
                missing=[r for r, j in s["jobs"].items() if j["state"] == "waived" or r in gaps]
                + (["unexamined-files"] if unexamined else []))


def notices(s, op, role):
    """Ready-to-forward text only. Native delivery remains the host's responsibility."""
    messages = []
    if op == "done":
        label = s["plan"]["technologies"].get(role) or role.title()
        messages.append(f"The {label} reviewer has completed its assignment." if role.startswith("tech-")
                        else f"The {label} has completed its assignment.")
    if op in ("done", "waive") and s["phase"] == "barrier":
        skipped = [name for name, job in s["jobs"].items() if job["state"] == "waived"]
        messages.append(("Available independent investigations are complete. Missing reviewers: "
                         + ", ".join(skipped) + ".") if skipped
                        else "All assigned reviewers have reported. Independent investigation is complete.")
    return messages


def event(s, op, role=None, value=None, confirmed=False):
    phase = s["phase"]
    check(s.get("schema") == 2, "Prior runs are read-only. Start a new review")
    require_instance(s)
    check(phase not in {"stopped", "verified"}, "Run is closed to reviewer events")
    if op == "stop":
        s["phase"] = "stopped"
    elif op == "limit":
        s["limit"] = ledger_limit(value)
    elif op == "capacity":
        # Native availability is additional room, not the user's preferred cap.
        # A refused spawn consumes neither a handle nor a recovery attempt.
        if value == "unknown":
            s["capacity"] = None
        else:
            free = 0 if value == "throttled" else free_slots(value)
            s["capacity"] = running_count(s) + free
    elif op == "plan":
        _plan(s, value)
    elif op == "coverage":
        _coverage(s, value)
    elif op == "incomplete":
        check(phase == "checking" and confirmed and (_gaps(s) or assignments.unseen(s)),
              "Require explicit acceptance of the remaining coverage gaps after follow-up")
        s["accepted_incomplete"] = now()
    elif op == "announced":
        check(phase == "barrier", "Wait for all assigned reviewers")
        s["phase"] = "analysis"
    elif op == "followup":
        check(phase == "analysis" or (phase == "checking" and value == "material"
                                      and "skeptic" not in s["jobs"]),
              "Announce completion and consolidate first")
        check(value in ("material", "routine"), "Specify material or routine")
        check(all(row["status"] != "pending" for row in s["obligations"].values()),
              "Record coverage for every planned obligation before follow-up")
        extra = []
        challenge = value == "material" or s["mode"] == "full"
        if s["plan"]["scout"] or _gaps(s) or assignments.unseen(s):
            extra.append("scout")
        if challenge:
            extra.append("skeptic")
        if len(s["pins"]) > 1 or challenge:
            extra.append("synthesizer")
        for name in extra:
            s["jobs"].setdefault(name, {"state": "waiting", "attempts": []})
        s["phase"] = "challenge" if extra else "checking"
    else:
        check(phase in ("independent", "challenge"), "Wrong stage for a reviewer event")
        check(s["obligations"], "Supply the review plan before dispatch")
        j = s["jobs"][role]
        state = j["state"]
        if op == "start":
            check(state == "waiting" and role in status(s)["next"], "Wait for an available slot")
            check(value and value.strip() and len(value) <= 160, "Supply a genuine runtime handle")
            check(all(a["handle"] != value for job in s["jobs"].values()
                      for a in job["attempts"]), "Use a fresh worker")
            j["attempts"].append({"handle": value, "start": now()})
            j["state"] = "running"
        elif op == "done":
            check(state == "running", "Require a running worker")
            assignments.complete(s, role, value)
            j["attempts"][-1]["finished"] = now()
            j["state"] = "reported"
        elif op == "fail":
            check(state in ("waiting", "running") and value in
                  ("unavailable", "partial", "timeout", "wrong-pin", "contaminated", "denied"),
                  "Use a failure code for an active or unlaunchable job")
            if state == "waiting":
                j["attempts"].append({"handle": None, "start": now()})
            j["attempts"][-1].update(failure=value, finished=now())
            j["state"] = "waiting" if len(j["attempts"]) < 2 else "blocked"
        elif op in ("retry", "waive"):
            check(confirmed and state == "blocked",
                  "Require explicit human decision after recovery has failed")
            j["state"] = "waiting" if op == "retry" else "waived"
            if op == "waive":
                for row in s["obligations"].values():
                    if row["role"] == role:
                        row.update(status="missing", evidence="Reviewer unavailable. Waiver confirmed")
        else:
            raise ValueError("Unknown event")
        if all(job["state"] in ("reported", "waived") for job in s["jobs"].values()):
            s["phase"] = "barrier" if phase == "independent" else "checking"
    s["history"].append([now(), op, role])


def verify(s, pins, packet):
    check(s.get("schema") == 2, "Prior runs are read-only. Start a new review")
    check(s["phase"] == "checking", "Complete investigation, announcement and follow-up first")
    fresh(s, pins)
    check(s["obligations"] and all(r["status"] in ("verified", "missing", "partial")
                                   and r.get("evidence") for r in s["obligations"].values()),
          "Record every coverage result")
    check(s.get("accepted_incomplete") or
          (not assignments.unseen(s) and all(s["jobs"][role]["state"] == "waived" for role in _gaps(s))),
          "Recover remaining gaps or obtain explicit acceptance of incomplete coverage")
    if s.get("previous"):
        from follow_up import require_reconciled
        require_reconciled(s)
    import evidence
    summary = evidence.verify_evidence(s, packet)
    check(not summary["findings"] or "skeptic" in s["jobs"],
          "New material claim. Run followup RUN material before verifying")
    if s.get("previous"):
        from follow_up import check_continuity
        check_continuity(s, summary)
    s.update(phase="verified", verified=now(), evidence=summary)


def check_gaps(s):
    return [c for c in s.get("evidence", {}).get("checks", []) if c["result"] != "passed"]


def accept_checks(s, confirmed):
    require_instance(s)
    check(s["phase"] == "verified" and confirmed and check_gaps(s),
          "Obtain acceptance of the specific failed or unverified checks after verification")
    s["accepted_checks"] = digest(check_gaps(s))


def pins_arg(cli):
    cli.add_argument("--pins", nargs="+", required=True, type=Path, help="scope JSON files in original order")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    n = sub.add_parser("new", aliases=["convene"], help="Plan a review of pinned PRs")
    n.add_argument("profile")
    n.add_argument("platform", choices=("codex", "claude"))
    n.add_argument("--limit", metavar="auto|N", help="Override the profile for this run (auto or 1–100)")
    n.add_argument("--available", metavar="N", help="Free child slots now, including zero. Omit if unknown")
    n.add_argument("--signal", action="append", default=[])
    n.add_argument("--technology", action="append", default=[])
    mode = n.add_mutually_exclusive_group()
    mode.add_argument("--full", "--full-council", "--comprehensive", action="store_true", default=None,
                      help="Full Gauntlet with all relevant specialists and all second-pass roles")
    mode.add_argument("--adaptive", dest="full", action="store_false", default=None,
                      help="Adaptive depth based on change risk")
    pins_arg(n)
    for op in ("capacity", "suggest", "brief", "leads", "accept-checks", "status", "start", "done", "fail", "retry", "waive", "stop",
               "plan", "map", "coverage", "incomplete", "announced", "followup", "verify", "limit", "forget"):
        p = sub.add_parser(op)
        p.add_argument("run")
        if op in ("brief", "start", "done", "fail", "retry", "waive"):
            p.add_argument("role")
        if op == "capacity":
            p.add_argument("value", metavar="N|unknown|throttled",
                           help="Additional free child slots, one launch probe at a time, or back off")
        elif op == "limit":
            p.add_argument("value", metavar="auto|N", help="Change this run only (auto or 1–100)")
        elif op in ("start", "fail", "followup"):
            p.add_argument("value", help="handle, failure code or material/routine")
        if op in ("retry", "waive", "forget", "incomplete", "accept-checks"):
            p.add_argument("--confirmed", action="store_true", required=True)
        if op == "verify":
            pins_arg(p)
            p.add_argument("--evidence", type=Path, required=True, help="Private evidence packet")
    a = parser.parse_args()
    try:
        if a.op in ("coverage", "plan", "done"):
            a.value = json.load(sys.stdin)
        with locked():
            if a.op in ("convene", "new"):
                if a.full is None:
                    prefs = profile_store.load(a.profile).get("preferences", {})
                    mode_id = profile_store.canonical_mode(prefs.get("mode", "adaptive"))
                    a.full = mode_id == "full"
                s = new(a.profile, [read(f) for f in a.pins], a.platform, a.limit,
                        a.signal, a.technology, a.full, available=a.available)
            else:
                path = filename(a.run)
                if a.op == "forget":
                    ledger = home() / "reservations.json"
                    if ledger.exists():
                        check(not any(row["run"] == a.run and row["status"] == "reserved"
                                      for row in read(ledger).values()), "Resolve pending outcomes first")
                    old = read(path)
                    if old.get("schema") == 2:
                        from follow_up import index
                        pointer = index(old)
                        if pointer.exists() and read(pointer) == a.run:
                            pointer.unlink()
                    for target, nonce in old.get("drafts", {}).items():
                        preview = preview_path(target)
                        if preview.exists() and read(preview) == digest(nonce):
                            preview.unlink()
                    path.unlink()
                    return
                s = read(path)
                check(s["id"] == a.run, "Wrong review ledger")
                if a.op in ("brief", "suggest", "map", "leads"):
                    fresh(s, s["pins"])
                    if a.op == "brief":
                        result = assignments.brief(s, a.role)
                    elif a.op == "suggest":
                        result = assignments.suggest(s)
                    elif a.op == "leads":
                        import integrity
                        result = integrity.leads(s["profile"], s["pins"])
                    else:
                        check(s["phase"] in ("analysis", "challenge", "checking", "verified"),
                              "Announce independent completion first")
                        result = dict(obligations=coverage_map(s), unseen=assignments.unseen(s))
                    print(json.dumps(result, indent=2))
                    return
                if a.op == "accept-checks":
                    accept_checks(s, a.confirmed)
                elif a.op == "verify":
                    verify(s, [read(f) for f in a.pins], read(a.evidence))
                elif a.op != "status":
                    event(s, a.op, getattr(a, "role", None), getattr(a, "value", None),
                          getattr(a, "confirmed", False))
            if a.op != "status":
                save(filename(s["id"]), s)
                if a.op == "verify":
                    from follow_up import remember
                    remember(s)
            result = status(s)
            if a.op in ("done", "waive"):
                result["notices"] = notices(s, a.op, a.role)
            if a.op == "verify":
                result["evidence"] = s["evidence"]
            if a.op in ("convene", "new", "status"):
                result.update(plan=s["plan"], platform=s["platform"], created=s["created"])
            print(json.dumps(result, indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

"""Git Gauntlet. Render and bind a one-use action to a verified run. Never posts, edits, or pushes."""
import argparse
from collections import Counter
import html
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys

import review
import roster
from help import version
from recommendation import choices, decide
from review import check, digest
import scope
import profile_store


def line(value):
    return isinstance(value, str) and value.strip() and value.isprintable()


def member_name(role):
    if role == "chief":
        return "The Chief Reviewer"
    if role in roster.CORE + roster.OPTIONAL + ("skeptic", "synthesizer", "scout"):
        return "The " + role.title()
    return role


FIELDS = ("tool", "model", "reasoning", "implementation")
PRIOR_FORMATS = ("compact", "expanded", "council", "legacy")


def literal(value):
    """Keep runtime labels inside their Markdown text, including specialist names."""
    return re.sub(r"[\\`*_\[\]~@#|]", lambda m: f"&#{ord(m[0])};", html.escape(value, quote=False))


def reviewer_name(s, role):
    technologies = s.get("plan", {}).get("technologies", {})
    if role in technologies:
        return literal(technologies[role]) + " specialist"
    return literal(member_name(role))


def disclosure(s, participants):
    required = {"chief"} | {k for k, job in s["jobs"].items() if job["attempts"] and
                           any(a["handle"] for a in job["attempts"])}
    check(isinstance(participants, dict) and required.issubset(participants),
          "Include the Chief and every participating agent")
    for role, data in participants.items():
        check(line(role) and isinstance(data, dict) and set(data) == set(FIELDS)
              and all(line(data[k]) for k in FIELDS),
              "Supply tool, model, reasoning and implementation for each role")
    platform = {"codex": "Codex", "claude": "Claude Code"}[s["platform"]]
    mode = profile_store.mode_name(s["mode"])

    # Factor out only fields that match across the entire roster. Keep the
    # other fields together so no model or effort is attributed by inference.
    groups = {}
    counts = {k: Counter() for k in FIELDS}
    for role in sorted(participants, key=lambda r: (r != "chief", r)):
        data = participants[role]
        for k in FIELDS:
            counts[k][data[k]] += 1
        groups.setdefault(tuple(data[k] for k in FIELDS), []).append(reviewer_name(s, role))

    involvement = counts["implementation"]
    if set(involvement) <= {"no", "none"}:
        note = "No implementation involvement"
    else:
        note = "Implementation involvement — " + ", ".join(
            literal(v) if len(involvement) == 1 else f"{literal(v)} ({n})"
            for v, n in involvement.items())
    lines = [f"AI review with Git Gauntlet ({platform} · {mode}) · {note}"]
    missing = review.status(s)["missing"]
    if missing:
        lines.extend(["", "**Incomplete coverage** — " + ", ".join(reviewer_name(s, r) for r in missing)])

    models = counts["model"]
    def model_label(value):
        return "Model not exposed" if value == "not exposed" else value

    total = len(participants)
    caption = f"{total} reviewer" + ("s" if total != 1 else "")
    summary = " · ".join(model_label(v) if len(models) == 1 else f"{model_label(v)} ({n})"
                         for v, n in models.items())
    if len(summary) > 90:
        summary = "Models and settings"
    lines.extend(["", "<details>", f"<summary>{caption} · {html.escape(summary)}</summary>", ""])
    shared = []
    tool = next(iter(counts["tool"]))
    if len(counts["tool"]) == 1 and tool not in (platform, s["platform"]):
        shared.append("Tool " + literal(tool))
    if len(models) == 1 and summary == "Models and settings":
        shared.append("Model " + literal(next(iter(models))))
    if len(counts["reasoning"]) == 1:
        shared.append("Reasoning effort " + literal(next(iter(counts["reasoning"]))))
    if shared:
        lines.extend([" · ".join(shared), ""])
    for values, names in groups.items():
        labels = [literal(model_label(v)) if k == "model" else k.title() + " " + literal(v)
                  for k, v in zip(FIELDS, values) if len(counts[k]) > 1]
        prefix = "- **" + " · ".join(labels) + "** — " if labels else ""
        lines.append(prefix + ", ".join(names))
    return "\n".join([*lines, "", "</details>"])


def _target(s, plan, settling=False):
    check(s["phase"] == "verified", "Complete the review and verification first")
    if not settling:
        review.require_instance(s)
        check(s.get("schema") == 2 and s.get("evidence", {}).get("revision") == s["revision"]
              and digest(s["pins"]) == s["revision"],
              "Require a fresh Git Gauntlet review and verified evidence")
    p = next((x for x in s["pins"] if x["url"] == plan["target"]), None)
    check(p and plan["head"] == p["head"], "Wrong pull request or head")
    return p


def recommend(s, request):
    check(set(request) == {"target", "head", "assessment"},
          "Supply target, head and the Chief's assessment")
    return decide(s, _target(s, request), request["assessment"])


def _inline(s, pin, plan, historical):
    from evidence import inline_finding, raised_by
    result = []
    seen = set()
    fields = {"path", "line", "side", "body"}
    for comment in plan["comments"]:
        check(isinstance(comment, dict) and set(comment) == (fields if historical else fields | {"finding"})
              and comment["path"] in pin["paths"] and comment["side"] in ("LEFT", "RIGHT")
              and type(comment["line"]) is int and comment["line"] > 0
              and isinstance(comment["body"], str) and comment["body"].strip(),
              "Specify finding ID, changed path, exact line, diff side and comment text")
        wire = {key: comment[key] for key in ("path", "line", "side", "body")}
        identity = digest(dict(wire, body=wire["body"].rstrip()))
        check(identity not in seen, "Duplicate inline comment")
        seen.add(identity)
        if not historical:
            finding = inline_finding(s["evidence"], pin, comment)
            check(finding, "Require the exact finding and verified inline anchor or use the summary")
            roles = raised_by(s, finding)
            check(all(role in plan["participants"] for role in roles),
                  "Include every reporting reviewer in the disclosure")
            names = [reviewer_name(s, role) for role in roles]
            credit = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
            wire["body"] = comment["body"].rstrip() + f"\n\n*Raised by {credit}.*"
        result.append(wire)
    return result


def _prepare(s, plan, *, settling=False):
    p = _target(s, plan, settling)
    kind = plan["kind"]
    common = {"target", "head", "kind"}
    result = dict(target=p["url"], viewer=p["viewer"], head=p["head"], kind=kind)
    decision = None
    if kind == "publish":
        fields = common | {"summary", "participants", "comments"}
        if settling:
            # Use the reserved event even if checks were subsequently accepted.
            # Historical plans contain an event but predate the assessment.
            check(set(plan) in (fields | {"event"}, fields | {"event", "assessment"}),
                  "Unexpected settlement fields")
            event = plan["event"]
        else:
            check(set(plan) - {"event"} == fields | {"assessment"},
                  "Supply a per-PR assessment and the complete publication draft")
            decision = decide(s, p, plan["assessment"])
            event = plan.get("event", decision["event"])
            check(event in (decision["event"], "COMMENT"),
                  "Use the recommended event or a neutral comment. Reassess before changing the verdict")
        check(event in {"COMMENT", "REQUEST_CHANGES", "APPROVE"}, "Invalid review event")
        check(event == "COMMENT" or p["relationship"] == "independent",
              "Only independent reviewers can use a non-neutral event here")
        check(not review.status(s)["missing"] or event != "APPROVE",
              "Cannot approve with incomplete coverage")
        check(isinstance(plan["summary"], str) and plan["summary"].strip()
              and isinstance(plan["comments"], list), "Require a summary and comment list")
        historical = settling and ("assessment" not in plan or "author" not in p)
        summary = plan["summary"].rstrip()
        if not historical:
            check(not summary.lstrip().startswith("@"), "Leave the opening author mention to the helper")
            author = scope.author_login(p.get("author"))
            if author:
                summary = f"@{author}\n\n" + summary
        body = summary + "\n\n" + disclosure(s, plan["participants"])
        result["payload"] = dict(commit_id=p["head"], event=event, body=body,
                                 comments=_inline(s, p, plan, historical))
    else:
        check(kind in ("implement", "push") and p["relationship"] in ("author", "contributor"),
              "Verified contribution required for corrections")
        check(isinstance(plan["changes"], list) and plan["changes"] and all(map(line, plan["changes"])),
              "List exact selected corrections")
        result.update(changes=plan["changes"])
        if kind == "implement":
            check(set(plan) == common | {"changes"}, "Unexpected correction fields")
        else:
            check(set(plan) == common | {"changes", "commit", "verifier", "validation"},
                  "Unexpected push fields")
            check(s.get("implemented", {}).get(p["url"]) == digest(plan["changes"]),
                  "Require matching completed local corrections")
            check(p["head_repo"] and re.fullmatch("[0-9a-f]{40}", plan["commit"])
                  and plan["commit"] != p["head"], "Require a new verified commit and a live branch")
            verifier = plan["verifier"]
            if not settling:
                check(isinstance(verifier, dict) and set(verifier) == {"handle", "commit", "status"}
                      and verifier["status"] == "verified" and verifier["commit"] == plan["commit"]
                      and line(verifier["handle"]) and len(verifier["handle"]) <= 160
                      and all(a["handle"] != verifier["handle"] for job in s["jobs"].values()
                              for a in job["attempts"]),
                      "Require a fresh independent verifier of this exact commit")
            check(line(plan["validation"]), "Correction validation required")
            result.update(commit=plan["commit"], destination=p["head_repo"], branch=p["head_ref"],
                          verifier=plan["verifier"], validation=plan["validation"])
    return result, decision


def render(s, plan):
    return _prepare(s, plan)[0]


def old_publication(s, plan, rendered, style):
    """Reconstruct historical bytes for duplicate checks and settlement only."""
    if style == "compact":
        lines = [disclosure(s, plan["participants"])]
    elif style == "legacy":
        mode = "adaptive" if s["mode"] == "adaptive" else "comprehensive"
        lines = [f"AI review with independent-review ({s['platform']}, {mode} mode)."]
    else:
        platform = {"codex": "Codex", "claude": "Claude Code"}[s["platform"]]
        brand = "Code Council (code-council)" if style == "council" else "Git Gauntlet (git-gauntlet)"
        mode = profile_store.mode_name(s["mode"])
        if style == "council" and s["mode"] != "adaptive":
            mode = "Full Council"
        lines = [f"AI review with {brand} · {platform} · {mode}"]
    if style != "compact":
        for role, data in sorted(plan["participants"].items()):
            label = role if style == "legacy" else member_name(role)
            lines.append(f"- {label} — " + ", ".join(f"{k} {data[k]}" for k in FIELDS))
        missing = review.status(s)["missing"]
        if missing:
            lines.append("Incomplete coverage — " + ", ".join(missing))
    body = plan["summary"].rstrip() + "\n\n" + "\n".join(lines)
    comments = [{k: v for k, v in c.items() if k != "finding"} for c in plan["comments"]]
    return dict(rendered, payload=dict(rendered["payload"], body=body, comments=comments))


def fingerprint(s, rendered, nonce, plan, decision):
    fields = ["git-gauntlet", version(), s["id"], s["revision"], rendered, nonce]
    if plan["kind"] == "publish":
        # Keep exact role IDs, judgment and check acceptance private, but bind
        # them even when they produce the same rendered GitHub payload.
        fields.extend([plan, decision, s["evidence"], s.get("accepted_checks")])
    return digest(fields)


def preview(s, plan):
    rendered, decision = _prepare(s, plan)
    nonce = secrets.token_hex(16)
    key = fingerprint(s, rendered, nonce, plan, decision)
    # The CLI holds the shared lock across pointer and run writes. A partial
    # write invalidates the old grant and requires presenting another preview.
    review.save(review.preview_path(plan["target"]), digest(nonce))
    s["drafts"][plan["target"]] = nonce
    result = {"preview": rendered, "fingerprint": key}
    if decision:
        result["recommendation"] = decision
        result["choices"] = choices(decision, rendered["payload"]["event"])
        if not decision["allowed_events"]:
            result["fingerprint"] = None
            del s["drafts"][plan["target"]]
    return result


def live(s):
    """Re-read all linked PRs with the original viewer. No comment reads."""
    profile = profile_store.load(s["profile"])
    identities = profile["identities"]
    provider = scope.GitHub()
    check(provider.viewer().lower() == identities[0], "Authenticated viewer changed")
    pins = []
    for old in s["pins"]:
        path = profile_store.approved(profile, old["repo"])["path"]
        pins.append(scope.pin(old["repo"], old["number"], path, identities, provider=provider))
    return pins


def claim(s, plan, approved, previous, read_current=live):
    rendered, decision = _prepare(s, plan)
    if decision:
        check(rendered["payload"]["event"] in decision["allowed_events"],
              "Private draft only. Verify eligibility and obtain fresh authorization")
    nonce = s["drafts"].get(plan["target"])
    key = fingerprint(s, rendered, nonce, plan, decision)
    pointer = review.preview_path(plan["target"])
    check(nonce and approved == key and pointer.exists() and review.read(pointer) == digest(nonce),
          "Present the exact draft and obtain explicit human authorization")
    # Same wire action across runs must not be blindly retried after a timeout.
    identity = {k: v for k, v in rendered.items() if k not in ("validation", "verifier")}
    ref = digest(identity if plan["kind"] != "implement" else [s["id"], identity])
    check(ref not in previous, "Already reserved or confirmed. Inspect outcome before any retry")
    if plan["kind"] == "publish":
        check(all(digest(old_publication(s, plan, rendered, style)) not in previous
                  for style in PRIOR_FORMATS),
              "Existing review from a prior release. Verify its receipt before any retry")
    check(not any(row["status"] == "reserved" and row["target_hash"] == digest(plan["target"])
                  for row in previous.values()), "Resolve the prior uncertain operation on this target")
    review.fresh(s, read_current(s))
    pointer.unlink()
    del s["drafts"][plan["target"]]
    previous[ref] = {"status": "reserved", "run": s["id"], "time": review.now(),
                     "kind": plan["kind"], "target_hash": digest(plan["target"]),
                     "action_hash": digest(rendered)}
    if decision:
        previous[ref].update(event=rendered["payload"]["event"], plan_hash=digest(plan))
    return {"reservation": ref, "action": rendered}


def settle(s, plan, previous, ref, outcome):
    row = previous[ref]
    if "plan_hash" in row:
        check(row["plan_hash"] == digest(plan), "Use the exact reserved publication plan")
        plan = dict(plan, event=row["event"])
    rendered, _ = _prepare(s, plan, settling=True)
    if plan["kind"] == "publish" and row["action_hash"] != digest(rendered):
        for style in PRIOR_FORMATS:
            prior = old_publication(s, plan, rendered, style)
            if row["action_hash"] == digest(prior):
                rendered = prior
                break
    check(row["status"] == "reserved" and row["run"] == s["id"] and
          row["action_hash"] == digest(rendered), "No matching unresolved reservation")
    if outcome == "confirmed":
        row.update(status="confirmed", settled=review.now())
        if plan["kind"] == "implement":
            s.setdefault("implemented", {})[plan["target"]] = digest(plan["changes"])
    elif outcome == "absent":
        # Invalidate the prior preview as well. A retry requires a new human decision.
        review.preview_path(plan["target"]).unlink(missing_ok=True)
        del previous[ref]
        s["drafts"].pop(plan["target"], None)
    else:
        raise ValueError("Uncertain outcomes must remain reserved")
    return rendered


def push_check(rendered, checkout):
    """Check the locally verified tip, fast-forward ancestry and scope of the proposed ref."""
    check(checkout and checkout.is_absolute() and checkout.is_dir(),
          "Provide --checkout with the absolute path of the isolated correction checkout")
    head, commit = rendered["head"], rendered["commit"]
    check(scope._git(checkout, "rev-parse", "--verify", "HEAD").strip() == commit,
          "Checkout tip differs from the proposed commit")
    check(not scope._git(checkout, "status", "--porcelain", "--untracked-files=normal"),
          "Review and reconcile uncommitted work before pushing")
    check(scope._git(checkout, "rev-parse", "--is-shallow-repository").strip() == "false",
          "Verify the full correction history")
    grafts = scope._git(checkout, "rev-parse", "--git-path", "info/grafts").rstrip("\n")
    check(not (checkout / grafts).exists(), "Cannot verify altered Git history")
    scope._git(checkout, "check-ref-format", "refs/heads/" + rendered["branch"])
    scope._git(checkout, "merge-base", "--is-ancestor", head, commit)
    check(scope._git(checkout, "diff", "--name-only", "--no-textconv", "--no-ext-diff",
                     "--no-renames", "--ignore-submodules=none", head, commit, "--"),
          "No correction delta from the reviewed head")


def publication_check(state, rendered, expected, *, settling=False):
    from receipt import check_publication
    target = next(p for p in state["pins"] if p["url"] == rendered["target"])
    profile = profile_store.load(state["profile"])
    profile_store.approved(profile, target["repo"])
    check(profile["identities"][0] == target["viewer"], "Account differs from original viewer")
    return check_publication(target, rendered, expected=expected, settling=settling)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["recommend", "preview", "claim", "confirmed", "absent"])
    parser.add_argument("run")
    parser.add_argument("reference", nargs="?", help="approved fingerprint or reservation ID")
    parser.add_argument("--human-authorized", action="store_true")
    parser.add_argument("--verified-outcome", action="store_true")
    parser.add_argument("--checkout", type=Path, help="isolated checkout for a push claim")
    args = parser.parse_args()
    try:
        plan = json.load(sys.stdin)
        with review.locked():
            path = review.filename(args.run)
            state = review.read(path)
            if args.operation == "recommend":
                print(json.dumps(recommend(state, plan), indent=2, ensure_ascii=False))
                return
            ledger = review.home() / "reservations.json"
            rows = review.read(ledger) if ledger.exists() else {}
            if args.operation == "preview":
                result = preview(state, plan)
            elif args.operation == "claim":
                check(args.human_authorized, "Wait for explicit authorization in this conversation")
                try:
                    result = claim(state, plan, args.reference, rows)
                    if plan["kind"] == "push":
                        push_check(result["action"], args.checkout)
                    if plan["kind"] == "publish":
                        publication_check(state, result["action"], expected=False)
                except Exception:
                    # Consume stale or failed previews even when a live recheck fails.
                    state["drafts"].pop(plan["target"], None)
                    review.save(path, state)
                    raise
            else:
                check(args.verified_outcome, "Verify outcome with first-party evidence")
                rendered = settle(state, plan, rows, args.reference, args.operation)
                result = {"outcome": args.operation}
                if plan["kind"] == "publish":
                    url = publication_check(state, rendered, settling=True,
                                            expected=args.operation == "confirmed")
                    if url:
                        result["url"] = url
            review.save(path, state)
            if args.operation != "preview":
                review.save(ledger, rows)
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

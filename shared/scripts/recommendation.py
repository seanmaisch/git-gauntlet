"""Check the Chief's per-PR judgment against a verified run. No publication or persistence."""

import review
import scope
from review import check, digest


def _text(value):
    return isinstance(value, str) and value.isprintable() and bool(value.strip())


def decide(run, pin, assessment):
    """The Chief establishes impact, containment and eligibility. The ledger constrains the event."""
    check(isinstance(assessment, dict) and set(assessment) == {
        "merge", "validation", "eligibility", "findings", "rationale", "conditions"},
        "Supply merge, validation, eligibility, findings, rationale and conditions for this PR")
    merge, eligibility = assessment["merge"], assessment["eligibility"]
    validation, findings = assessment["validation"], assessment["findings"]
    conditions = assessment["conditions"]
    check(merge in ("merge", "conditional", "hold", "insufficient")
          and validation in ("sufficient", "insufficient")
          and eligibility in ("eligible", "comment-only", "unknown", "ineligible"),
          "Specify the merge judgment, validation sufficiency and review eligibility")
    check(_text(assessment["rationale"]) and isinstance(conditions, list)
          and all(map(_text, conditions)), "Explain the decision and list concrete approval conditions")
    check(merge == "merge" or conditions, "Explain what would change this merge decision")

    def owns(anchor):
        return anchor["repo"] == pin["repo"] and anchor["number"] == pin["number"]

    verified = {item["id"]: item for item in run["evidence"]["findings"] if owns(item)}
    check(isinstance(findings, dict) and set(findings) == set(verified)
          and all(v in ("merge-blocker", "contained", "nonblocking", "unresolved")
                  for v in findings.values()),
          "Classify exactly the verified finding IDs for this target and revision")
    blockers = sorted(k for k, v in findings.items() if v == "merge-blocker")
    check(not blockers or merge == "hold", "A verified merge blocker requires a hold")
    for key in blockers:
        item = verified[key]
        check(any(owns(a) and a.get("changed") is True for a in [item, *item.get("support", [])]),
              f"{key} needs a verified citation to the introducing change on this PR")
    check(merge != "merge" or "unresolved" not in findings.values(),
          "Resolve material uncertainty before recommending merge")

    # Approval restrictions apply across the linked run. A proved need for
    # corrections on this target can stand even with other validation gaps.
    constraints = []
    author = scope.author_login(pin.get("author"))
    if not author:
        constraints.append("No verified GitHub author login. Refresh the PR scope before posting.")
    if pin["relationship"] != "independent":
        constraints.append("The reviewer is not verified as independent.")
    if eligibility != "eligible":
        constraints.append("Formal review eligibility is " + eligibility + ".")
    formal = not constraints
    missing = review.status(run)["missing"]
    if missing:
        constraints.append("Required review coverage is incomplete.")
    gaps = review.check_gaps(run)
    if gaps and run.get("accepted_checks") != digest(gaps):
        constraints.append("Failed or unverified checks need resolution or explicit acceptance.")
    if validation == "insufficient":
        constraints.append("Validation does not support approval.")
    if merge == "merge" and (missing or validation == "insufficient"):
        merge = "insufficient"

    if formal and blockers:
        event = "REQUEST_CHANGES"
    elif merge == "merge" and not constraints:
        check(not conditions, "Move optional or rollout-only work out of pre-approval conditions")
        event = "APPROVE"
    else:
        event = "COMMENT"

    private_only = not author or pin["relationship"] == "unknown" or eligibility in ("ineligible", "unknown")
    allowed = [] if private_only else ["COMMENT"]
    if event != "COMMENT":
        allowed.insert(0, event)
    return dict(target=pin["url"], head=pin["head"], viewer=pin["viewer"], merge=merge,
                event=event, rationale=assessment["rationale"], conditions=conditions,
                blockers=blockers, constraints=constraints, allowed_events=allowed)


def choices(decision, event):
    """Display after the full preview. Only the first option can authorize that exact payload."""
    options = []
    if event in decision["allowed_events"]:
        if event == decision["event"]:
            options.append(f"Submit recommended review — {event} (Recommended)")
        else:
            options.append(f"Submit the revised review — {event}")
        if event != "COMMENT":
            options.append("Prepare a COMMENT instead for fresh approval")
        options.append("Reassess the action or edit the feedback")
    else:
        options.append("Verify eligibility or edit the private feedback")
    return options + ["Investigate further", "Keep private"]

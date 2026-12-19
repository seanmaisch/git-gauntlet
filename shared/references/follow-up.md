# Revisit a pull request

Start a new pinned review and refresh discovery at every head. Before dispatch, `follow_up.py RUN` returns the latest verified run ID for this profile instance, viewer and exact URL set. Offer a follow-up unless the user already chose. A new or reset profile, older record without an instance binding, or missing record requires a fresh review. Keep previous conclusions and third-party feedback out of independent assignments.

1. Attach the latest or explicitly chosen earlier review with `follow_up.py RUN --previous OLD_RUN`. Inspect the returned heads and changed paths. A changed account, PR set, target, base, merge base, fork, branch, requirements, missing history or rewritten head prevents reuse. Start fresh for major rewrites or changed assumptions too.
2. Plan current obligations. Prioritize changes since the preceding head, unchanged consumers, tests and rollout compatibility. Review the entire merge-base-to-head change. Preserve the usual core reviewers, completion notices and barrier.
3. After `review.py announced RUN`, retrieve earlier anchors with `follow_up.py RUN --prior`. Use each anchor's `origin` commit, run and revision to reconstruct the trigger. An unverified anchor can be several reviews old. Reproduce against current pins. Consult the private earlier report only within approved scope. If evidence is unavailable, say so.
4. For any proposed closure, choose `review.py followup RUN material`. Give the Skeptic the failure condition, requirement and current pins. Withhold prior conclusions. Ask whether each concern is resolved, superseded, partial, outstanding or unverified. Examine contrary results directly.
5. In `checking`, supply a private transient JSON object to `follow_up.py RUN --resolve < FILE`. Include every prior ID exactly once, or `{}` for none. Each explanation must be a single factual line of at most 300 characters without personal details, code or credentials.

```json
{
  "F1": {
    "status": "resolved",
    "evidence": "A missing limit alone triggers the default. The zero boundary test now passes.",
    "verifier": "resolved",
    "citation": {
      "repo": "owner/project", "number": 7, "tree": "head",
      "path": "lib/bounds.py", "start": 8, "end": 8,
      "quote": "    return 5 if limit is None else limit"
    }
  },
  "F2": {"status": "unverified", "evidence": "The isolated fixture could not exercise the retry path."}
}
```

- **Resolved or superseded.** Require a reported Skeptic, its disposition in `verifier`, an explanation and a current [source citation](evidence.md) on the original PR. Cite the safeguard or changed behavior. Repeating the unchanged original excerpt alone cannot close a concern. If the Skeptic disagrees, supply a separate, non-overlapping current citation as `counter` and explain why that evidence changes the decision. Otherwise keep the concern open. The helper checks coordinates and hashes. The Chief must confirm the actual verdict, causality and relevance. Remove the transient file after use.
- **Outstanding or partial.** Supply only status and explanation. Include a confirmed finding with the same ID and PR in the new evidence packet. Use new IDs for new issues.
- **Unverified.** Supply only status and explanation. Record a partial or missing obligation for this PR or a linked one, and follow the incomplete-review procedure. The historical anchor remains open across subsequent follow-ups, separate from current confirmed findings. Never use it to authorize an inline comment.

After the barrier, compare [release judgments](synthesis.md#release-judgment) with the authorized prior report when available. The ledger stores evidence anchors without earlier ratings. If ratings are unavailable reassess from source and say what cannot be compared. Preserve every disposition and the current technical evidence. Summarize unchanged nonblockers briefly by ID. Elevate them only for a material change in evidence, exposure or consequences, such as an upcoming activation removing a safeguard. Explain the change. Additional low-priority findings alone do not justify a new correction cycle. Continue full coverage and independent challenge on every requested review.

Reevaluate the **Merge recommendation** and [**Recommended GitHub action**](actions.md#recommend-a-github-action) independently for each current PR. Recheck eligibility, coverage, validation and linked exposure. Explain what changed. A verified fix can move a previous `REQUEST_CHANGES` to `APPROVE` even with optional suggestions left. Unresolved material uncertainty without a verified merge blocker warrants `COMMENT`. Never inherit the previous event or its authorization.

Report revisions, each decision, disagreements, new regressions and remaining uncertainty. Automatically prepare a fresh private preview for each recommended event and obtain fresh permission before any submission. This workflow leaves remote threads untouched. If the prior review missed a problem, verify the trigger at the earlier head before proposing [a private learning investigation](learning.md). Obtain separate consent to retain a private evaluation case. Keep user history out of distributions.

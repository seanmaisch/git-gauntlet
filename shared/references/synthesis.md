# Synthesis

## Test claims, including a clean verdict

1. Map reports onto the scope inventory. Mark every file, deletion, unchanged dependency, actor, configuration and linked boundary examined, irrelevant with reason, or missing. Recover omissions. Do not infer that silence means coverage. Distinguish source inspection from executed checks.
2. Group claims by violated invariant, trigger, first bad transition and remedy. Preserve distinct effects or different fixes under a common cause. Never count matching agents as evidence. Resolve disagreements with the actual caller, contract, data shape, permission gate, flag state, tests and deployment history. Preserve a defensible alternative if evidence cannot decide.
3. Reconstruct each material issue at both merge base and head. Trace supported inputs through every compensating control. Establish reachability, introduction or amplification, the affected cohort, observable consequence, severity and confidence. Test a counterexample. Inspect adjacent functionality, disabled flags and stale state. Compare the current base separately. Identify latent bugs that the patch exposes. Label anything unchanged as pre-existing.
4. Connect independent observations. Check transactions spanning systems, timing and retries, caching, migrations, overlapping permissions, partial failure and telemetry. For linked changes build a producer/consumer version matrix including both mixed states, flags, writes under new code, rollback and stale clients. Name affected PRs and the safe deploy order, if any. Preserve separate fix owners and approvals. Matching new heads alone cannot prove a safe rollout.
5. Use the required second pass. A fresh [Skeptic](roles/skeptic.md) receives neutral falsifiable claims and the pins without votes, prior severity, author names or preferred conclusion. The [Synthesizer](roles/synthesizer.md) receives only the necessary evidence and contradictions. Give the Scout only the neutral coverage map and approved source context. All three work separately from first-pass reviewers. Commission additional targeted collaboration when evidence conflicts, boundaries interact or a missing safeguard could change the verdict. Share the minimum relevant excerpts after the barrier. Record participants and decisions. For a newly material claim, get fresh independent challenge before relying on it. Apply the same failure and explicit incomplete-coverage rule even for follow-ups outside the base ledger.
6. Personally verify every proposed blocker and public comment. Inspect actual tests and their assertions. Run focused, credential-free checks only when isolated. Record exact commands, inputs, host/runtime, revision, result, skips, limitations and cost when available. Keep unexecuted test designs distinct. Use current official sources for version-sensitive or specialized claims, with access dates and applicability. Never send private terms, URLs or code to a public search service. Unverifiable exposure, compliance, accessibility or legal interpretation remains a question for appropriate testing or qualified people.

## Engineering judgment

Prefer the smallest change that protects an observed invariant. Decide whether two pieces of logic must evolve together before recommending reuse. Separate similar expressions with different owners or lifetimes can be safer. An abstraction earns its cost through current variability, testing needs or an established next use. Compare real migration, reliability and support costs before recommending a vendor-neutral layer. Prefer a local fix unless the shared behavior actually belongs to multiple consumers. Respect established conventions while identifying measurable harm when challenging them. Explain when leaving a change intact is the strongest recommendation.

## Merge recommendation

Use this heading first in the private report. Lead with the decision and explain the most important reason in everyday words. Keep technical details below the plain-language examples. Use **hold**, **merge after specified checks**, **merge** or **insufficient coverage** with reasons, separately for each PR and for the rollout. Missing essential evidence precludes an unconditional merge recommendation. Include the precise revisions, requirements and scope, depth, roles that actually participated and gaps.

## What would change

Include this private section by default in both review modes and on follow-ups when proposing fixes. Help someone unfamiliar with the code answer “What would happen if we fixed all of these?” For multiple fixes, summarize the overall result in one sentence here or in the recommendation. Flag any required order or trade-off. Keep alternatives separate.

- Cover every actionable finding in priority order. Use its ID or a short matching title. Group IDs only when the same example explains them all. Use a compact table or short pairs. Keep code, jargon and severity labels in **Findings**.
- **Before the fix** describes the reviewed version, which may never have shipped. Give a concrete person, action and observable result. **After the proposed fix** repeats the same situation and explains what would change and why it matters. Use conditional language. Never imply a proposal was implemented, tested or deployed.
- Use plausible, anonymous examples grounded in the verified path. For a risk, say what *could* happen, under which condition and what still needs checking. For internal improvements, explain the effect on the people doing the work. Say when users would see no direct change. Never invent customer harm, savings or metrics.
- On follow-up, distinguish verified changes from remaining proposals. Skip this section when there is no proposed change. Keep it out of public drafts by default. Preserve all technical evidence below.

| Finding | Before the fix | After the proposed fix |
|---|---|---|
| F1 · Sold-out items | A shopper selects a sold-out size and can add it to their bag. | The shopper would see “Sold out” and could choose another size before checkout. |

Use the example only as a writing guide. Include only outcomes supported by the actual remedy.

## Findings

Use this heading for the prioritized evidence.

- Separate confirmed defects and regressions, credible risks requiring verification, unmet requirements, concrete harmful outcomes, meaningful improvements, architecture, relevant prior debt and open questions. Omit empty sections. Keep user consequences with the associated cause. Avoid repeating one issue under several headings.
- For each material concern supply an imperative title, PR, symbol and narrow line range, trigger, technical trace from merge base to reviewed head, consequence, evidence and contrary evidence, severity, confidence, fix owner, smallest resolution and regression check. Mark which evidence would change the conclusion. Include meaningful disagreements and rejected false positives when informative.
- Severity describes impact and urgency. P0 is a critical broad blocker, P1 urgent harm, P2 an ordinary actionable defect and P3 low but material impact. Confidence describes evidence. High requires reproduction or a complete demonstrated path, medium has a bounded unverified premise and low is an investigation lead. Never inflate severity to compensate for uncertainty.
- Include validation results, known omissions, rollout order, next actions and residual risks. When no actionable introduced defect qualifies say **No findings.** Give the positive evidence and remaining limits. Respect [publication boundaries](actions.md).

## Where human review matters

Only when useful, list up to three consequential decisions in priority order. Identify the file, policy or rollout boundary, the exact question and why a person can resolve it. Include meaningful defenses of the change. Never invent praise, follow-up tasks or findings. On a [follow-up](follow-up.md), show earlier dispositions and separate new defects.

## Reviewers

List each participating member by name and assignment, the review mode, any unavailable roles or missing checks, and who verified material claims. Keep names and roles distinct from votes. The Chief Reviewer owns the recommendation.

## External assessments

Only when explicitly requested, keep the original assessment fixed first. Separately obtain the named review within authorized scope. Compare pins, assumptions, counterexamples and evidence. Reproduce disputed behavior where safe. Label supported, refuted, duplicate, stale and unresolved claims, and explain any recommendation change. Recheck affected drafts and obtain fresh authorization. No external assessment can authorize an action or delay independent completion by default.

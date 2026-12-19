# Synthesis

## Test claims, including a clean verdict

1. Map reports onto the scope inventory. Mark every file, deletion, unchanged dependency, actor, configuration and linked boundary examined, irrelevant with reason, or missing. Recover omissions. Do not infer that silence means coverage. Distinguish source inspection from executed checks.
2. Group claims by violated invariant, trigger, first bad transition and remedy. Preserve distinct effects or different fixes under a common cause. Never count matching agents as evidence. Resolve disagreements with the actual caller, contract, data shape, permission gate, flag state, tests and deployment history. Preserve a defensible alternative if evidence cannot decide.
3. Reconstruct each material issue at both merge base and head. Trace supported inputs through every compensating control. Establish reachability, introduction or amplification, affected population and observable consequence. Test a counterexample. Inspect adjacent functionality, disabled flags and stale state. Compare the current base separately. Identify latent bugs that the patch exposes. Label anything unchanged as pre-existing.
4. Connect independent observations. Check transactions spanning systems, timing and retries, caching, migrations, overlapping permissions, partial failure and telemetry. For linked changes build a producer/consumer version matrix including both mixed states, flags, writes under new code, rollback and stale clients. Name affected PRs and the safe deploy order, if any. Preserve separate fix owners and approvals. Matching new heads alone cannot prove a safe rollout.
5. Use the required second pass. A fresh [Skeptic](roles/skeptic.md) receives neutral falsifiable claims and the pins without votes, prior severity, author names or preferred conclusion. The [Synthesizer](roles/synthesizer.md) receives only the necessary evidence and contradictions. Give the Scout only the neutral coverage map and approved source context. All three work separately from first-pass reviewers. Commission additional targeted collaboration when evidence conflicts, boundaries interact or a missing safeguard could change the verdict. Share the minimum relevant excerpts after the barrier. Record participants and decisions. For a newly material claim, get fresh independent challenge before relying on it. Apply the same failure and explicit incomplete-coverage rule even for follow-ups outside the base ledger.
6. Personally verify every proposed blocker and public comment. Inspect actual tests and their assertions. Run focused, credential-free checks only when isolated. Record exact commands, inputs, host/runtime, revision, result, skips, limitations and cost when available. Keep unexecuted test designs distinct. Use current official sources for version-sensitive or specialized claims, with access dates and applicability. Never send private terms, URLs or code to a public search service. Unverifiable exposure, compliance, accessibility or legal interpretation remains a question for appropriate testing or qualified people.

## Engineering judgment

Prefer the smallest change that protects an observed invariant. Decide whether two pieces of logic must evolve together before recommending reuse. Separate similar expressions with different owners or lifetimes can be safer. An abstraction earns its cost through current variability, testing needs or an established next use. Compare real migration, reliability and support costs before recommending a vendor-neutral layer. Prefer a local fix unless the shared behavior actually belongs to multiple consumers. Respect established conventions while identifying measurable harm when challenging them. Explain when leaving a change intact is the strongest recommendation.

## Release judgment

In both modes independently assess [impact, likelihood, confidence and urgency](assignment.md#assess-each-material-concern) for each material concern, including on follow-up. Preserve full investigation, challenge and evidence requirements even for deferred work.

1. **Estimate exposure.** Describe a realistic sequence, who is eligible, how often they attempt it and how narrow the window is. Distinguish observations from inference. Consider repeated attempts, scale and triggers that cluster together, such as delays and retries. A small group can encounter a defect on every use. A forced reproduction proves possibility. When historical counts inform a new risk, give two short statements. “Observed” preserves the event measured, population, denominator and period. “With this change” describes the projected outcome conditionally. Never attribute past incidents to an unshipped revision or convert counts of operations into counts of users. Use **unknown** when frequency lacks support and name the smallest check that would change the decision. Missing usage data alone establishes neither safety nor a reason to block.
2. **Locate the first harmful step.** Check whether merging deploys automatically, which flags and jobs actually run, shared data and real external effects, mixed versions, detection, recovery and rollback. Assess both current exposure and what enabling a feature changes. A gate must cover every relevant writer or caller. If containment is uncertain, specify what to verify before relying on it.
3. **Challenge both the claim and the delay.** Give the fresh Skeptic neutral facts and request an independent judgment on each, without proposed priorities or decisions. Reconcile dissent. For every hold explain the credible trigger, who suffers what harm, why waiting materially reduces that risk, why a narrower mitigation or targeted check is insufficient and what clears the hold. Compare the benefit with the cost of delaying unrelated work. Limit the hold to the affected step, feature or operation where possible.

Usually schedule rare, recoverable problems for follow-up. Serious or irreversible harm with a credible path can warrant a hold even when rare. Honor explicit release requirements at the step they govern. A category label, agent count, high confidence or number of open findings alone cannot justify delay. Preserve **insufficient coverage** for missing essential investigation and keep all approval safeguards.

Assign **one overall priority** after weighing these factors. P0 calls for immediate action against critical harm, P1 for serious near-term risk, P2 for a material planned correction and P3 for a low-priority improvement or exceptional recoverable case. Explain any surprising ranking. Keep the decision about which step can proceed separate from priority. Avoid point formulas and assumed rates.

## Merge recommendation

Start the private report with this decision block for **each PR**, identifying the target and reviewed revision. Use the [GitHub action framework](actions.md#recommend-a-github-action). The Chief owns both judgments.

**Merge recommendation** — Choose **merge**, **merge after specified checks**, **hold** or **insufficient coverage**. Say what can proceed now in everyday words.

**Recommended GitHub action** — Give exactly one event, `APPROVE`, `REQUEST_CHANGES` or `COMMENT`.

**Rationale** — Connect the decisive evidence and remaining exposure to the merge decision and event. Explain any restriction on formal review. When evidence is inconclusive, identify the answer, safeguard or test result that would change the decision.

**Required to earn approval** — When applicable, number only the necessary corrections, clarifications and checks. Keep optional suggestions separate. If the only barrier is independence or eligibility, identify who can review instead of inventing work for the author.

Give separate staging and production rollout decisions where applicable, naming conditions, linked order and any feature that stays off. Identify coupled steps explicitly. A verified rollout gate may let a safe PR merge now. A pending essential pre-merge check precludes unconditional approval. If a code correction is necessary to merge, say **hold** and name the verified finding. Missing essential evidence precludes an unconditional merge recommendation.

Then list only relevant groups in this order, using IDs and short actions. Put each issue in its most useful group once. When a response or follow-up raises several distinct requests or questions, number them in Markdown and indent supporting details and conditional questions under the relevant item. Preserve finding IDs across reviews, even when list positions change.

1. **Fix now** — what must change before the affected step.
2. **Before rollout** — checks, decisions or changes required before wider exposure.
3. **Validate in staging** — a safe focused test and the result that would change the decision.
4. **Nonblocking follow-up** — scheduled improvements and exceptional cases, summarized briefly.

For example, “Merge and stage with the export job disabled. Verify that queued jobs also stay paused. Fix the duplicate export before enabling that job in production.” Include precise revisions, requirements, scope, depth, actual participants and gaps below the summary. Keep technical details below the plain-language examples.

## What would change

Include this private section by default in both review modes and on follow-ups when proposing fixes. Help someone unfamiliar with the code answer “What would happen if we fixed all of these?” For multiple fixes, summarize the overall result in one sentence here or in the recommendation. Flag any required order or trade-off. Keep alternatives separate.

- Cover every actionable finding in priority order. Use its ID or a short matching title. Group IDs only when the same example explains them all. Use a compact table or short pairs. Keep code, jargon and priority labels in **Findings**.
- **Before the fix** describes the reviewed version, which may never have shipped. Give a concrete person, action and observable result. **After the proposed fix** repeats the same situation and explains what would change and why it matters. Use conditional language. Never imply a proposal was implemented, tested or deployed.
- Use plausible, anonymous examples grounded in the verified path. For a risk, say what *could* happen, under which condition and what still needs checking. For internal improvements, explain the effect on the people doing the work. Say when users would see no direct change. Never invent customer harm, savings or metrics.
- On follow-up, distinguish verified changes from remaining proposals. Skip this section when there is no proposed change. Keep it out of public drafts by default. Preserve all technical evidence below.

| Finding | Before the fix | After the proposed fix |
|---|---|---|
| F1 · Sold-out items | A shopper selects a sold-out size and can add it to their bag. | The shopper would see “Sold out” and could choose another size before checkout. |

Use the example only as a writing guide. Include only outcomes supported by the actual remedy.

## Findings

Use this heading for the prioritized evidence.

Preserve the reporting role IDs for each surviving finding as you merge duplicates. Distinguish reviewers who independently raised the issue from those who only verified it. Carry the former into [inline attribution](evidence.md#final-packet).

- Separate confirmed defects and regressions, credible risks requiring verification, unmet requirements, concrete harmful outcomes, meaningful improvements, architecture, relevant prior debt and open questions. Omit empty sections. Keep user consequences with the associated cause. Avoid repeating one issue under several headings.
- For each material concern supply an imperative title, PR, symbol and narrow line range, trigger, technical trace from merge base to reviewed head, consequence, evidence and contrary evidence, fix owner, smallest resolution and regression check. Mark which evidence would change the conclusion. Include meaningful disagreements and rejected false positives when informative.
- Show P0–P3 and the four judgments with their rationale, affected step and what would change the decision. A compact line can suffice, for example “P3 · minor impact · exceptional likelihood · high confidence · scheduled follow-up. Only overlapping manual refreshes show an old label. Reload restores it and saved data stays correct.”
- Include validation results, known omissions, rollout order, next actions and residual risks. When no actionable introduced defect qualifies say **No findings.** Give the positive evidence and remaining limits. Respect [publication boundaries](actions.md).

## Where human review matters

Only when useful, list up to three consequential decisions in priority order. Identify the file, policy or rollout boundary, the exact question and why a person can resolve it. Include meaningful defenses of the change. Never invent praise, follow-up tasks or findings. On a [follow-up](follow-up.md), show earlier dispositions and separate new defects.

## Reviewers

List each participating member by name and assignment, the review mode, any unavailable roles or missing checks, and who verified material claims. Keep names and roles distinct from votes. The Chief Reviewer owns the recommendation.

## External assessments

Only when explicitly requested, keep the original assessment fixed first. Separately obtain the named review within authorized scope. Compare pins, assumptions, counterexamples and evidence. Reproduce disputed behavior where safe. Label supported, refuted, duplicate, stale and unresolved claims, and explain any recommendation change. Recheck affected drafts and obtain fresh authorization. No external assessment can authorize an action or delay independent completion by default.

# Choosing reviewers

Read [The Chief Reviewer](roles/chief.md). Keep this index with the lead. Give each investigator only the common review rules, their own role card and their assignment. The planner chooses assignments. Actual delegation, tracking and recovery belong to the platform workflow.

## Determine relevance before opening a run

1. Inventory every changed path, including deleted paths, generated outputs and each side of a rename. Trace imports and owners to consumers. Identify new contracts, privilege and persistence boundaries, user journeys, scale, rollout order, irreversibility, prior incidents and the cost of being wrong. A tiny default-value change can have more impact than a large generated diff.
2. Compare current evidence to the approved profile. Use repository facts to locate dependencies, conventions and affected paths. Confirm each fact at the pinned revision before relying on it. Keep existing reviews and conclusions out of this inventory.
3. Give the planner **all** applicable signals below. Use repeated `--signal` arguments in the review workflow. It supplies changed paths and detects linked PRs. File formats are hints only. Explicitly supply signals for behavior, operational impact, unknown file formats and unchanged consumers. Use `--signal ROLE_ID` to require additional first-pass reviewers. Do not pass raw PR text or arbitrary labels as signals.
4. Add specialists for unfamiliar technologies or domains with the process below. Compare the generated plan with the inventory. Account for every affected boundary, high-impact failure mode and required test. Expand missing coverage before dispatch. If material scope was missed after dispatch, preserve accurate status, re-plan with full coverage on the pinned revisions and use fresh assignments. Never silently drop a planned role to meet a budget.

### Responsibility index

In either mode, always commission separate independent assignments for [The Advocate](roles/advocate.md) on intended outcomes, [The Detective](roles/detective.md) on correctness and [The Guardian](roles/guardian.md) on regression risk.

| Signals to consider | Additional role and assignment |
|---|---|
| `journey`, `ui`, `domain` | [The Explorer](roles/explorer.md) follows affected people through the entire task. |
| `history`, `domain`, `high-risk` | [The Historian](roles/historian.md) checks past failures, design constraints and reverts. |
| `shared`, `complex`, `abstraction` | [The Architect](roles/architect.md) examines coupling, policy ownership and reuse. |
| `abstraction`, `complex` | [The Craftsman](roles/craftsman.md) checks maintainability and local idioms. |
| `abstraction`, `complex` | [The Minimalist](roles/minimalist.md) challenges unsupported generality and accidental scope. |
| `performance` | [The Optimizer](roles/optimizer.md) models resource consumption and realistic load. |
| `code`, `tests` | [The Examiner](roles/examiner.md) assesses observable behavior and test effectiveness. |
| `api`, `shared`, `linked` | [The Diplomat](roles/diplomat.md) verifies actual consumers and mixed-version behavior. |
| `security`, `auth` | [The Sentinel](roles/sentinel.md) checks trust, access and defensive policy. |
| `dependencies` | [The Watchman](roles/watchman.md) checks provenance, version exposure and advisories. |
| `privacy` | [The Steward](roles/steward.md) traces collection, disclosure, consent and retention. |
| `licensing` or `counselor` | [The Counselor](roles/counselor.md) identifies legal or compliance questions for qualified review. |
| `accessibility`, `ui` | [The Equalizer](roles/equalizer.md) checks barriers against WCAG 2.2 AA. |
| `deployment`, `migration`, `linked` | [The Operator](roles/operator.md) validates release order and reversibility. |
| `reliability`, `external`, `high-risk` | [The Responder](roles/responder.md) examines recovery and observability. |
| `billing` | [The Accountant](roles/accountant.md) verifies amounts, access and entitlements. |
| `analytics` | [The Analyst](roles/analyst.md) checks metrics, attribution and experimentation. |
| `external` | [The Integrator](roles/integrator.md) verifies third-party contracts. |
| `data`, `migration`, `concurrency` | [The Custodian](roles/custodian.md) examines consistency, replay and durability. |

Each signal can commission multiple roles. Use `python3 -B scripts/roster.py --list` from the installed skill directory for the exact mapping. Preview a synthetic change with this command.

```sh
python3 -B scripts/roster.py --path src/charge.py --signal billing \
  --signal external --signal concurrency --technology "Currency rounding rules"
```

## Depth

**Adaptive** uses the required trio and all directly relevant disciplines. Add `complex` for intertwined state transitions, design changes or uncertain interaction effects. Add `high-risk` for high-impact, hard-to-reverse or broad changes. These signals complement subject-specific coverage. A metadata-only change can stay with the trio when there is no other impact.

**Full Gauntlet** adds adjacent expertise via `--full`. Include every relevant reviewer. Check every row above, require every relevant role even if no automatic hint matched, and record a concise rationale for omitted disciplines. Trace indirect and legacy consumers, opposite flag states, interrupted transitions, compatibility permutations and the previous failure history. Ask for discriminating checks and counterevidence on every material path. Validate the most consequential favorable conclusions too. Concurrency caps change timing only.

## Creating specialists

For each unfamiliar or materially version-sensitive mechanism, pass a short, neutral `--technology` label, for example `--technology "Queue delivery semantics"`. Include language, runtime, framework, datastore, infrastructure and domain expertise as relevant. Use one label per distinct assignment. A newly present package that never reaches the change can be recorded in discovery without a separate investigator.

Read the plan's `technologies` map from role ID to label. Use [the technology card](roles/technology.md) for every `tech-*` ID. Give the agent a human-readable name, such as “The Queue Delivery Specialist”, and a narrowly framed investigation. State the mechanism, relevant version evidence, requirements, affected boundaries, safe validation options and version-matched references to consult. When incompatible versions need different investigators, include the version in each label. Keep identifiers free of confidential names and raw content. Use the generated ID unchanged for tracking.

## Engineering judgment and follow-up

A specialist should explain why the current implementation may be correct. Contrast a localized patch with shared functionality by checking who owns the invariant, what must change together and the cost of divergence. Prefer a small verified fix over speculative infrastructure. Reject recommendations based solely on style, line counts, possible future reuse, unfamiliar idioms or vendor preference. Retain conventions unless there is a concrete adverse effect. Report an incorrect implementation and its real-world consequences separately, including when guards make a suspected failure unreachable.

The 26 standing roles include the Chief, 22 first-pass reviewers and three second-pass specialists. Technology assignments are additional. [The Scout](roles/scout.md) gets the neutral coverage map after independent completion. Full Gauntlet always includes the Scout. Adaptive requests the Scout for `complex`, `high-risk`, explicit `--signal scout` or unresolved coverage, including files nobody examined. In Full Gauntlet, prioritize safe targeted mutation checks, isolated user journeys, prior incidents, counterexamples to clean conclusions and alternative designs where the decision is consequential. Escalate selectively in Adaptive. Never manufacture a check or delay a decision for irrelevant work.

During synthesis, after independent investigation is complete, [The Skeptic](roles/skeptic.md) challenges claims in a fresh context and [The Synthesizer](roles/synthesizer.md) connects causes and resolves contradictions as required by the review workflow. Neither replaces first-pass coverage. Give the Skeptic falsifiable claims without votes or prior verdicts. Keep evidence and judgment distinct throughout.

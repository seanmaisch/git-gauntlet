# Learn privately from a correction or review

For a repeatable comparison after retaining a proposed lesson, use [private replays](evaluation.md). Evaluate before promoting a new version. The pass or failure recorded here remains a human judgment.

Use `learn <fix PR URL> [--original <PR URL>]` or `feedback <review run ID>` after the platform's normal skill prefix. Natural descriptions work too. Start in the selected private workspace. Respect [discovery](discovery.md) and [scope](scope.md). Use the same trusted Python invocation and private scratch directory as [review](procedure.md). This is a read-only investigation until explicit approval. Never open other reviewers' threads without a separate reconciliation request.

## Trace the incident

1. Establish the affected person, concrete before and after behavior, expected contract and exact failure condition. Check whether the correction actually works. For an approved checkout run `incident.py PROFILE OWNER/REPO --fix N`. Add `--original N` when known. Identify the likely introducing change from the changed symbols, pinned history and callers. Distinguish the introducing commit from a later change that merely exposed it. Ask before accessing another repository. Investigate each approved linked repository separately.
2. Use `--run ID` to bind a verified local review to this profile and PR. A single-target original may suggest a candidate ID. Check the actual reviewed revision, which can predate the final head. For feedback, use `--run ID` alone and identify the disputed finding or recommendation. Closed and merged PRs are supported where the original comparison is available. Recover ambiguous history from an authorized immutable comparison or report a gap. Never infer a miss merely because a fix exists.
3. Give a fresh reviewer the original requirements and only a screened snapshot of the earlier comparison. Exclude future history, the fix, discussion, previous assessments, new rule, answer key and shared notes. No network or mutable checkout access. If isolation is unavailable, record the limitation. Observe the usual completion barrier. Only afterward inspect `incident.py PROFILE OWNER/REPO --run ID --after-replay`, relevant earlier private evidence and any current safeguards. Never attribute an individual error from a missing report. Distinguish a known issue, changed requirement, unsupported input and a defect the earlier team could have found.
4. Diagnose the smallest change to coverage, investigation or verification that would have helped. For a false positive, demonstrate the guard or intended behavior. For a missed defect reproduce it at the reviewed head and establish it was absent from the prior findings. If the evidence is insufficient keep it a historical example or unresolved question. Present a reusable, neutral question and a counterexample where the code is correct. Prefer no new rule if an existing one suffices.
5. Test with fresh contexts on the original and a correct control, then on an unseen variation when available. Record actual observations, skipped tests and uncertainty. A passing trial catches the defect and defends the control, or corrects a false alarm while still detecting a true defect. Present **What happened**, **Why it escaped review**, **What to check next time**, evidence, scope, cost and limitations in plain language. Offer private retention, revision, discard or a separate [proposal to maintainers](knowledge.md#propose-a-knowledge-pr). Retaining a replay case requires separate permission.

## Preview the exact lesson

Prepare one JSON object outside the checkout. The example is fictional. Replace it with verified evidence. Use neutral synthetic descriptions without source text, addresses, secrets, names or URLs.

```json
{
  "kind": "historical-defect", "cause": "coverage", "fix": 9,
  "summary": "A disabled quota allowed five sends.",
  "evidence": "The correction distinguishes a zero allowance from a missing allowance.",
  "replay": "passed", "trial": "The reviewer identified the boundary and accepted the guarded version.",
  "rule": {
    "id": "quota-zero", "version": 1, "status": "active",
    "title": "Zero allowances", "reviewers": ["guardian", "detective"],
    "match": {"paths": ["**/quota.py"]},
    "question": "Which values distinguish a disabled allowance from a missing setting?",
    "exception": "An upstream validator may already reject zero."
  }
}
```

- Choose `historical-defect` when there is no attributable run. For `miss`, `false-positive`, `recommendation`, `correction`, `execution` or `success` include `run` and a short `reproduction` explaining the evidence at that revision. For a false positive include the verified `finding` ID. Supply optional integer `fix` and `original` PR numbers in this repository. Include at least one PR number or run ID.
- Choose the main cause from `knowledge`, `business-rule`, `coverage`, `investigation`, `reasoning`, `synthesis`, `verification`, `false-positive`, `execution`, `unavailable-evidence`, `effective-check`. Use `replay` of `passed`, `failed` or `unavailable`. Only passed lessons can become active. Record what the trial showed in `trial`.
- Match one or more of `paths` (case-sensitive globs, * spans directories, leading **/ also matches the root), `signals` (declared or detected), `technologies` (declared labels). Each supplied dimension must match at least one value. Use first-pass role IDs or a selected generated technology ID. An active match can add a relevant role. It cannot remove coverage or confer permissions. Reviewers receive only the question. Recheck its relevance at every head.

Run `learning.py PROFILE OWNER/REPO preview < FILE`. Show the exact returned record and fingerprint. The preview saves nothing. Only after explicit consent for this version run `learning.py PROFILE OWNER/REPO save --fingerprint HASH --confirmed < FILE`. Changed content, evidence or scope requires a new preview and consent. Use `list` to inspect these private records and `forget ID --confirmed` after confirming removal. Start each ID at version 1 and increment by one for any correction or status change. Status is `proposed`, `active`, `needs-review`, `retired`, `superseded` or `rejected`. Optional `replaces` records another ID. Retire that record separately. Earlier [free-form lessons](discovery.md) remain advisory until explicitly converted and approved.

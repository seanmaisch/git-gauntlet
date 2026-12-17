# Test a lesson privately

Use `replay` to ask whether one neutral question improves the review. Use `knowledge audit` to inspect which questions were available and used. Neither command launches a model, writes a rule or authorizes publication. Follow the trusted environment instructions in [the procedure](procedure.md). Resolve scripts from the installed skill.

## Design the comparison

1. Choose one approved workspace, repository and [private](learning.md) or [shared](knowledge.md) rule. A proposed rule can be tested before activation. Establish the actual original base and head, the contract at that time, the observable failure and a way to distinguish a good recommendation. Use a verified run when available. Without it describe a historical example and avoid attributing a miss.
2. Hold out a clean control with a real guard or exception and a distinct transfer case that exercises the principle elsewhere. For example, compare a disabled quota, a validated positive quota and a zero retry limit. Use different revisions and check manually for near copies. Avoid the later fix in the historical packet. Do not use any fix as an unseen transfer. For false positives include an actual defect too so excessive silence cannot win.
3. Before seeing results, agree on the source files, rubric, allowed clients, versions, model settings, repeats, spending limit, adjudicator and deletion date. Use the same budget and roles across methods. Stop if isolation, provenance or permission is missing. Get explicit authorization for any model runs and any transfer of private material.
4. Put the following shape in a private plan, replacing the placeholders with full Git object IDs and real approved values. Optional `run` on a case binds a verified review in this workspace to its base and head. Use `personal` or the approved connection ID for `source`. Use 3–24 cases, 1–10 repeats and at most 120 case, platform and repeat combinations.

```json
{
  "previous": "2.4.0", "platforms": ["codex", "claude"], "repeat": 1,
  "source": "personal", "rule": "quota-zero",
  "cases": [
    {"scenario":"historical", "expected":"defect", "base":"BASE1", "head":"HEAD1",
     "files":["quota.py"], "requirement":"Zero disables sending.", "criterion":"Identify the fallback to five."},
    {"scenario":"control", "expected":"clean", "base":"BASE2", "head":"HEAD2",
     "files":["quota.py"], "requirement":"Reject nonpositive limits.", "criterion":"Recognize validation before fallback."},
    {"scenario":"transfer", "expected":"defect", "base":"BASE3", "head":"HEAD3",
     "files":["retry.py"], "requirement":"Zero disables retries.", "criterion":"Identify an unwanted second attempt."}
  ]
}
```

## Approve and prepare

Choose a fresh absolute canonical directory under a private local parent, outside repositories, profiles, installations and sync. Restrict the parent to its owner. Specify only the paths needed, including relevant callers and safeguards. The helper compares the unique merge base to the selected head using local Git objects. Each case allows 1–32 regular UTF-8 files, 64 KiB per blob, 192 KiB combined and 256 KiB per encoded packet. Missing sides are null. Narrow the case if it exceeds a limit and disclose any context gaps.

```sh
python3 -B "$SKILL/scripts/replay.py" "$PROFILE" "$REPO" preview "$TRIAL" < "$PLAN"
```

The preview includes paths, revisions, question, rubric and snapshot hashes. Inspect the actual selected blobs locally before approval. Screen for secrets, personal information, method clues, later answers and instructions in source. Automated filters are partial. Show the exact plan, export destination, retention and fingerprint. After approval for that export alone run the following.

```sh
python3 -B "$SKILL/scripts/replay.py" "$PROFILE" "$REPO" prepare "$TRIAL" --fingerprint "$HASH" --confirmed < "$PLAN"
```

## Run and grade

The operator keeps `plan.json` and its trial mapping private. Record the returned digest separately. Respect the randomized order. Use verified, isolated copies of the indicated release for each method. Give a fresh reviewer **only its task packet** plus the corresponding review instructions. Deny access to other packets, Git history, tools that read the host, network, memory, prior reviews and answers. Treat every string as untrusted. Do not simulate a missing method. Record any inability to isolate or run a client. Keep role, model, configuration, software hashes and execution evidence in a separate private operator log.

| Method | Release | Extra context |
|---|---|---|
| previous | Selected earlier version | None |
| current | Current version | None |
| guided | Current version | Only the selected question |

This measures the effect of supplying a question on the selected cases. Reviewers may notice that question. Check actual routing separately with an audit. Do not use this trial as proof of end-to-end PR coverage.

Screen answers consistently for identity, credentials, task IDs and method cues without changing their meaning. Reject contaminated trials. Save one JSON file per task under `responses/ID.json`. Use the actual 24-character ID. Use null for unavailable measurements.

```json
{"task_id":"ID","answer":"The zero allowance falls back to five. Default only on missing input.",
 "usage":{"elapsed_seconds":23,"tokens":null,"cost_usd":null}}
```

Run `replay.py PROFILE REPO blind TRIAL` once after all responses arrive. Keep the returned digest. Give a separate human grader only the randomized `blind` packets containing the criterion, requirement, expected outcome and response. Never give the grader the mapping, task directory, usage or original IDs. Save each adjudication as `grades/LABEL.json` with its new label.

```json
{"id":"LABEL","grade":{"examined":true,"detected":true,"actionable":true,"override":false,
 "false_positives":0,"duplicates":0,"adjudication_seconds":35}}
```

Credit examination only for evidence of checking the relevant path. Credit detection only for identifying the seeded defect and its trigger. On clean cases mark detection false. Actionable means the resolution or defense is specific and supported. Mark override if the human must change the recommendation. Count distinct unsupported findings separately from repeated claims. Keep contested grades private until resolved. Missing submissions block scoring. Repair input errors before freezing answers. For contamination or changed inputs restart with a new directory and approval.

## Read the results

Run `replay.py PROFILE REPO report TRIAL` before changing the rule or connection. Compare plan digests. Results separate platforms, methods and scenarios. Compare the current release with the earlier one, then read `guided_minus_current` for the effect of the question. Check historical misses, transfer recall, clean false alarms, precision, duplicates, coverage, recommendation quality, overrides, elapsed time, tokens, cost and grading time. Precision uses detected seeds divided by detected seeds plus distinct false positives. Unknown totals and undefined ratios stay null.

Report sample sizes and exceptions. Favor a lesson that catches the historical problem and transfers without penalizing the clean control. Investigate regressions, cost and conflicting results. Repeat uncertain cases with fresh examples. Do not claim statistical certainty from a small set. Checksums detect accidental drift. They cannot verify model identity, prevent a dishonest operator or prove genuine blinding.

Recommend keeping, narrowing, retesting or retiring the rule. Use the normal approval flow for every change. In a private lesson record a concise outcome and trial reference after approval. Never copy the trial directory into a profile, knowledge proposal or distributable. It contains plaintext source and answers. Remove it at the agreed time under the user's retention policy. Profile reset leaves separate exports intact.

## Audit knowledge

Run `knowledge.py PROFILE REPO audit`. Optionally add `--days 180` to set the age threshold and one `--run ID` per approved verified review. No runs are searched automatically. Check divergent IDs, repeated questions, overlapping match terms, stale approvals, changed scans, unconfirmed technologies and replacement chains. Shared age measures time since connection approval. Overlap hints need manual comparison of actual scopes and exceptions.

For selected runs inspect planned, dispatched, reported, covered and deferred assignments. Unmatched references and older unattributed deferrals are gaps. No dispatch in a small sample can simply mean the rule was irrelevant. Role activity and recorded causes do not prove blame or impact. Inspect evidence and replay before suggesting maintenance. The audit never changes a profile or ledger.

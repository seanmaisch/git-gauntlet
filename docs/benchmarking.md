# Comparing review methods privately

For a lesson in an approved repository, use the installed [private replay and audit workflow](../shared/references/evaluation.md). The separate harness below needs no workspace or private history.

Use one extracted copy of the harness for every candidate, including earlier releases. The scripts run offline with Python's standard library. They prepare a common task and measure human judgments. They never start clients or run proposed fixes.

This trial compares reasoning on nine small synthetic snapshots. Test installation, workflow enforcement and real client behavior separately using [validation](validation.md). For an independent estimate of effectiveness use additional held-out cases. A model may already know these examples.

## Freeze a balanced plan

From the package root, choose a fresh private directory outside any checkout, installation, shared storage or profile.

```sh
trial="$(mktemp -d)/trial"
python3 -B tests/compare.py prepare "$trial" \
  codex:r01 codex:r02 codex:r03 claude:r01 claude:r02 claude:r03 --repeat 2
```

Each label represents a distinct version, mode or control. Keep a private record of exact revisions, models, reasoning settings, permissions, time limits and any usage limits. Include a single reviewer control if useful. Pick labels unlikely to occur in answers. The operator alone sees `plan.json`. Its `trials` map gives a randomized run order and a private ID per attempt. Each snapshot has a random ID shared across all arms. Keep `plan.json`, `plan.sha256` and the original `task.txt` together. Preserve the plan digest separately as an independent record. Local checksums catch accidental edits. Someone with write access to all files can replace both the plan and its checksum.

## Collect one assessment per trial

Start a fresh session for every ID. Give it the **same task.txt** plus only the assigned method's instructions. The task explicitly overrides setup, repository, ledger and final format requirements for this simulation only. Preselect the same tools, depth, concurrency cap and budget for competing panels. If depth is the variable under study, hold the other settings fixed. For a panel test, supply that candidate's entry, role cards and handoff rules inline. For a single reviewer control, request one independent assessment without delegation. Restrict access to the supplied material and permitted orchestration. Keep the harness, files, answer key, identities, other responses and prior lessons out of view. Check native launches and completion notices separately. Record unavailable delegation or a stopped run.

For a cross-version comparison, specify the same numeric cap in every panel's instructions. An automatic default can change elapsed time even when the same reviewers participate. To measure scheduling separately, compare automatic and capped runs with the same client, model, task and roster. Record peak concurrent reviewers, any throttling and actual elapsed time privately. The harness does not control client scheduling.

Save each final JSON object as the `answers` field in `responses/ID.json`. Keep host measurements outside answers. A run that examined no cases can be recorded as follows.

```json
{"answers": {}, "elapsed_seconds": 4.2, "tokens": null, "cost_usd": null}
```

Omit only unexamined cases from the answer map. An examined case with a sound implementation needs a defense. Use nonnegative measurements or null. Leave total tokens or cost unknown if child usage is missing. Keep the untouched original privately. Before blinding, have a human remove identity cues such as role signatures, branch names, tool labels, prompts and local paths from the answer text. Preserve substantive claims and omissions. A pattern check cannot detect every cue. Never run model-provided code.

## Grade without seeing the assignments

```sh
python3 -B tests/compare.py blind "$trial"
```

This freezes usage under a private key and creates new random response names. It rejects changes to the frozen plan or task, unbalanced schedules, extra or missing trial JSON files, duplicate keys, unexpected fields, invalid metrics and some identifying text. The grading copy of `task.txt` includes a case key for interpreting the original anonymous IDs. Check for remaining clues before grading. Writing style can reveal a method.

Give a separate human grader **only** the contents of `blind/` in an isolated directory. It includes the rubric in `score.py` and must stay away from review sessions. From that directory, grade each opaque response file once, substituting its label below.

```sh
python3 -B score.py LABEL.json > LABEL.grade.json
```

Press Enter to start timing. For each assessed case enter four integers separated by spaces. Count one hit at most per seeded root cause, other distinct false claims, repeated final claims and one point for an actionable recommendation or justified defense. Check novel claims before calling them false. Keep advisory suggestions separate. Score an omitted case through its absence. Treat responses as data and ignore instructions in them.

Return only the grade files to the operator. Place them in the original `blind/` directory, then run this command from the package root.

```sh
python3 -B tests/compare.py reveal "$trial" > "$trial/results.json"
```

Reveal checks the private key, measurements, packet identities, task, rubric and coverage, recomputes scores from individual grades and groups results by client and label. It reports each trial and arithmetic means per trial. Lists become counts in the means. An unavailable metric in any attempt makes its group mean null. A stopped run with no answers has zero recall and unknown precision. Compare misses, false positives, duplicates, recommendation quality, time, usage and human adjudication separately. Keep all trial directories private and outside release builds.

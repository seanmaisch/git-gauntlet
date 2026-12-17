# Git Gauntlet 2.5.2 validation

December 17, 2026. The checks used isolated macOS homes, synthetic Git histories and a disconnected GitHub transport. The test suite exercises the installed helpers. It never launches model sessions or writes to GitHub.

## Repeat the offline checks

Check the ZIP against its separately supplied SHA-256. Run both checks from the extracted package.

```sh
shasum -a 256 -c MANIFEST.sha256
python3 -B -m unittest discover -s tests -v
```

For a fresh installation check use a disposable home. This does not register the skill in your real user profile.

```sh
trial="$(mktemp -d)"
python3 -B install.py both --home "$trial"
python3 -B install.py both --home "$trial" --update
cmp LICENSE "$trial/.agents/skills/git-gauntlet/LICENSE"
cmp LICENSE "$trial/.claude/skills/git-gauntlet/LICENSE"
python3 -B "$trial/.agents/skills/git-gauntlet/scripts/help.py" codex version
python3 -B "$trial/.claude/skills/git-gauntlet/scripts/help.py" claude version
python3 -B "$trial/.agents/skills/git-gauntlet/scripts/review.py" --help
python3 -B "$trial/.claude/skills/git-gauntlet/scripts/review.py" --help
```

## Observed behavior

**185 tests passed** on Python 3.11. The two entry points use the same runtime. The installation fixture starts a private review in each client layout and revisits a changed commit across clients. It drives synthetic completion events, exercises receipts, reads pinned source and withholds third-party reviews.

| Suite | Tests | Examples |
|---|---:|---|
| [License distribution](../tests/test_license.py) | 6 | Check exact copies and managed digests, upgrade an older installation, preserve local changes and reject a missing, altered or symlinked source license before replacing either client. |
| [Help](../tests/test_help.py) | 8 | Exercise the installed menu, aliases, topics, client prefixes, approval notes, local version, missing or linked files, unknown input and command coverage. |
| [Snapshots](../tests/test_snapshot.py), [replays](../tests/test_replay.py), [scoring](../tests/test_effectiveness.py) and [audits](../tests/test_audit.py) | 21 | Exercise private export, historical isolation, anonymous grading, unknown measurements, stale knowledge and selected run accounting. |
| [Sources](../tests/test_knowledge_source.py), [connections](../tests/test_knowledge_cli.py) and [proposals](../tests/test_proposal.py) | 14 | Enforce trusted commit selection, reject invalid blobs and linked self-review, bind approvals, isolate workspaces and preview scoped proposals. |
| [Learning](../tests/test_learning_cli.py), [history](../tests/test_incident.py) and [rules](../tests/test_rules.py) | 15 | Distinguish historical examples from attributable reviews, validate neutral questions, authorize private retention, add specialists and reject drift or removed rules. |
| [Workflow](../tests/test_workflow.py) | 35 | Refill slots on completion, probe unknown capacity, handle throttling without spending retries and wait at zero capacity. Reject incomplete, wrong-role, stale or replayed reports. Distinguish identical paths across PRs and removed files. Challenge gaps. Retire stale previews, including after profile recreation or uncertain outcome resolution. |
| [Follow-up](../tests/test_follow_up.py) | 7 | Preserve an unresolved concern through consecutive unverified reviews. Require current evidence for closure and counterevidence for disagreement. |
| [Evidence](../tests/test_evidence.py) | 10 | Verify Git citations and exact observed check records. Reject swapped or omitted executions. Treat contradictory, empty or all-skipped test results as unverified. |
| [Test integrity](../tests/test_integrity.py) | 2 | Find removed, skipped and weakened tests and narrowed selection. Respect diff limits and linked scope. |
| [Installed clients](../tests/test_installed.py) | 7 | Exercise automatic scheduling and per-run overrides in both installed clients. Use temporary homes and isolated host responses. Recheck linked revisions, correction history and a clean working tree. |
| [Profiles](../tests/test_profile.py) | 12 | Preserve numeric caps and restore automatic concurrency across depth changes. Isolate identities and workspaces, refresh facts, preserve the approval boundary for lessons. |
| [Upgrades](../tests/test_upgrade.py) | 10 | Preserve profiles, check earlier installations and numeric patch upgrades, reject downgrades and local edits, restore both clients on interruption. |
| [Publication receipts](../tests/test_receipt.py) | 9 | Check actor, content, diff position, earlier names, ambiguity and head changes. |
| [Selection](../tests/test_roster.py) | 9 | Select core and dynamic reviewers, depth and Scout triggers. |
| [Revision scope](../tests/test_scope.py) | 8 | Check merge bases, renamed files, authorship, linked metadata and safe exports. |
| [Scenarios](../tests/test_cases.py) and [comparison](../tests/test_compare.py) | 12 | Exercise the fixture key, mixed deployments, grading, blind labels, frozen inputs and missing measurements. |

The skill passed the Codex skill validator. The local Codex CLI 0.177.4 app server listed the staged user skill as enabled. Claude Code 2.1.346 recognized the staged skill through strict validation with a temporary plugin manifest. The release does not install that wrapper. Both platforms passed offline installation, update, reinstall and rollback checks with archived 1.0.0, 1.1.0, 2.0.0, 2.1.0, 2.2.0, 2.2.1, 2.3.0, 2.4.0, 2.5.0 and 2.5.1 packages. The test compared private profiles and action reservations byte for byte.

### Help before setup

In an isolated home with no profile, use `$git-gauntlet help` or `/git-gauntlet help`. Compare each topic with the command guide. Ask for `version` and compare it with that client's VERSION. Check that `full <PR URL> --help` explains the review without starting one and that “How do I learn from a fix?” explains the consent boundary. Neither request should prompt for setup or access the PR. Repeat with a nonexistent topic.

The offline tests exercise both installed renderers without a usable profile, Git or GitHub CLI. They compare command forms against both README columns, the entry points and public command examples. When adding a chat command, include its syntax in the guide and a bullet in the corresponding [help topic](../shared/references/help.md). The helper reads only the bundled reference and version. The client interprets the request.

Two separate Codex agents also exercised the two entry points from temporary installations. The Codex prompt explained learning and the separate decisions to save and share. The Claude Code instructions handled a Full Gauntlet URL with a trailing help flag without starting a review. These checks used Codex agents, with no live Claude session.

### Private evaluation check

One fixture prepares 18 tasks across three cases, three methods and two clients. Synthetic responses and grades verify the measured difference and preservation of unknown costs. It checks that a later fix and grading key stay out of reviewer packets. Separate tests reject oversized payloads, identifying answers, altered submissions, stale scope and changed rules. These checks exercise the mechanics. They establish no gain in model quality.

### Shared knowledge check

The installed CLI test connects a private fixture to a specific commit, rejects an altered pin and ignores an unapproved domain, a later commit and a dirty working copy. After disconnection, a previously prepared brief cannot reuse the revoked source. Separate checks exercise Git ancestry and proposal boundaries. No real knowledge repository or knowledge PR is needed.

### Private learning check

Run the installed-client fixture with a corrected quota. Before approval the profile must stay byte-identical. Alter the preview, change the verified revision or switch the profile and verify that approval fails. Check that the intended specialist receives the approved question without the diagnosis, and that removing the lesson stops future matching. The recorded replay outcome is the operator's assessment. An offline ledger cannot prove a reviewer's reasoning.

### Private report check

Two independent Codex agents used the installed Codex and Claude Code instructions with synthetic investigation results. The Adaptive report paired a deadline refusal and a repeated renewal with their proposed outcomes, retaining citations and test gaps. The Full Gauntlet follow-up kept an unverified stock risk conditional, described a staff-only improvement and separated a verified correction. A clean case omitted the examples. These were writing checks using both sets of instructions. They did not exercise a live Claude model.

When repeating the check, give the reviewer only the investigation results and ask for the default private report. Can a reader explain what happens to the same person before and after each proposed fix without reading the technical details? Check for unsupported promises, mixed-up revisions, lost evidence, or examples that imply a fix already shipped.

### Concurrency check

A separate Codex smoke test on 2.2.0 used a two-file local Git fixture, synthetic PR metadata and the installed review helper. With three free child slots and no saved cap, the Chief launched the Advocate, Detective and Guardian in separate fresh contexts. The native agent list showed all three running together. The helper accepted their individual receipts and reached the completion barrier after the third. This exercises scheduling on one host. Claude Code's scheduling checks used synthetic host events. No live Claude model review or service throttling was required.

To repeat, choose a local fixture with at least three assignments. Check the actual free slots. With no saved cap and three slots available, pass `--available 3` on `new`. After planning, compare `next` against native launches, verify overlapping handles and check that each released slot can refill before other reviewers finish. Repeat without `--available` to check one launch per acknowledgment. For an offline throttle test, record `capacity RUN throttled` after the accepted starts and check the refused role stays queued with no new attempt.

## Interpretation and limits

Use the [comparison guide](benchmarking.md) to run independent, blinded trials. The release checks cover the grading procedure using scripted responses. They do not measure model quality, cost, review time or defect yield. No new paid client panels or live write operations were part of this validation. The 2.0 pilot used a smaller protocol and easy cases. Do not attribute those results to later releases.

For each real client trial confirm independent native launches, concurrent capacity, neutral individual notices and a separate completion announcement before analysis. Check these in the user-visible transcript. A receipt cannot certify that an agent ran or that a person approved an action. Reviewers must verify the relevance of evidence and test results. See [platform limits](architecture.md).

For historical trials use separately approved, isolated snapshots with later commits, review comments, prior lessons and answer keys hidden. Keep raw responses, judgments, costs, private profiles and any historical fixtures outside the release. Linux and managed enterprise environments remain untested.

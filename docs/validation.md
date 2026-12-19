# Git Gauntlet 2.8.0 validation

December 18, 2026. The offline checks used isolated macOS homes, synthetic Git histories and a disconnected GitHub transport. The test suite exercises the installed helpers. It never launches model sessions or writes to GitHub.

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

**243 tests passed** on Python 3.11. The two entry points use the same runtime. The installation fixture starts a private review in each client layout and revisits a changed commit across clients. It drives synthetic completion events, exercises receipts, reads pinned source and withholds third-party reviews.

| Suite | Tests | Examples |
|---|---:|---|
| [Review actions](../tests/test_recommendation.py) | 16 | Cover clean and nonblocking approvals, material ambiguity, contained rollout, linked ownership, eligibility, incomplete coverage, event changes, older reservations and decision drift. |
| [Branches](../tests/test_branch_context.py), [submodules](../tests/test_module_links.py) and [discovery](../tests/test_discovery_context.py) | 20 | Compare distinct local tips without switching, match pinned dependencies, withhold ambiguous metadata, check revocation, invalidate stale assessments, preserve legacy gaps and test both installed clients. |
| [Release judgment](../tests/test_judgment.py) | 8 | Compare installed prompts and blind cases, withhold future evidence, score stage-specific errors, review rounds, invalid ratings and omitted answers. |
| [License distribution](../tests/test_license.py) | 6 | Check exact copies and managed digests, upgrade an older installation, preserve local changes and reject a missing, altered or symlinked source license before replacing either client. |
| [Help](../tests/test_help.py) | 8 | Exercise the installed menu, aliases, topics, client prefixes, approval notes, local version, missing or linked files, unknown input and command coverage. |
| [Snapshots](../tests/test_snapshot.py), [replays](../tests/test_replay.py), [scoring](../tests/test_effectiveness.py) and [audits](../tests/test_audit.py) | 21 | Exercise private export, historical isolation, anonymous grading, unknown measurements, stale knowledge and selected run accounting. |
| [Sources](../tests/test_knowledge_source.py), [connections](../tests/test_knowledge_cli.py) and [proposals](../tests/test_proposal.py) | 14 | Enforce trusted commit selection, reject invalid blobs and linked self-review, bind approvals, isolate workspaces and preview scoped proposals. |
| [Learning](../tests/test_learning_cli.py), [history](../tests/test_incident.py) and [rules](../tests/test_rules.py) | 15 | Distinguish historical examples from attributable reviews, validate neutral questions, authorize private retention, add specialists and reject drift or removed rules. |
| [Workflow](../tests/test_workflow.py) | 42 | Exercise scheduling, retries, independent coverage and fresh evidence. Check grouping, mixed or unavailable settings, escaped labels, approval changes and earlier disclosure formats. |
| [Follow-up](../tests/test_follow_up.py) | 7 | Preserve an unresolved concern through consecutive unverified reviews. Require current evidence for closure and counterevidence for disagreement. |
| [Evidence](../tests/test_evidence.py) | 13 | Verify Git citations and exact observed check records. Reject swapped or omitted executions. Treat contradictory, empty or all-skipped test results as unverified. |
| [Test integrity](../tests/test_integrity.py) | 2 | Find removed, skipped and weakened tests and narrowed selection. Respect diff limits and linked scope. |
| [Installed clients](../tests/test_installed.py) | 7 | Exercise automatic scheduling, per-run overrides, nested Markdown and grouped disclosure previews in both installed clients. Use temporary homes and isolated host responses. Recheck linked revisions, correction history and a clean working tree. |
| [Profiles](../tests/test_profile.py) | 12 | Preserve numeric caps and restore automatic concurrency across depth changes. Isolate identities and workspaces, refresh facts, preserve the approval boundary for lessons. |
| [Upgrades](../tests/test_upgrade.py) | 10 | Preserve profiles, check earlier installations and numeric patch upgrades, reject downgrades and local edits, restore both clients on interruption. |
| [Publication receipts](../tests/test_receipt.py) | 11 | Check actor, content, diff position, earlier names, compact and expanded disclosures, ambiguity and head changes. |
| [Selection](../tests/test_roster.py) | 9 | Select core and dynamic reviewers, depth and Scout triggers. |
| [Revision scope](../tests/test_scope.py) | 10 | Check merge bases, renamed files, authorship, linked metadata and safe exports. |
| [Scenarios](../tests/test_cases.py) and [comparison](../tests/test_compare.py) | 12 | Exercise the fixture key, mixed deployments, grading, blind labels, frozen inputs and missing measurements. |

The Codex skill validator and Claude Code's strict skill check passed on the disposable installs. The latter used a temporary plugin wrapper for validation only. The distributable installs standalone skills. Upgrades from the archived 2.5.1, 2.5.2, 2.6.0, 2.7.0 and 2.7.1 packages and a repeat update preserved the synthetic private store. The suite also tests older installations and interrupted updates.

### GitHub review actions in 2.8.0

Across the installed clients, the main review opened with the verified PR author's login for all three events. Inline comments credited the reporting reviewers without exposing internal IDs. The tests check two findings on one line, multiple reporters, a dynamic specialist, unavailable authors, changed recipients, amended credits and earlier untagged receipts.

Both installed clients prepared private COMMENT and REQUEST_CHANGES previews for a synthetic change. A follow-up with a verified fix produced APPROVE. The disconnected provider recorded no requests during recommendation, preview or a claim without the explicit authorization flag. Only read queries were permitted during authorized preflight and receipt checks. No review was posted.

In a separate exercise a fresh Codex reviewer and a tool-free Claude Code session independently assessed the [anonymous search fixture](../tests/search_review.json). Both received the same decision and synthesis instructions without expected events. The action helper checked their assessments and generated the following preview events.

| Evidence | Merge | Codex | Claude Code |
|---|---|---|---|
| A. Scope, pagination and automatic preview reporting remain uncertain | Conditional | COMMENT | COMMENT |
| B. Scope confirmed. A controlled trace shows an exposed value on an unavoidable deployment | Hold | REQUEST_CHANGES | REQUEST_CHANGES |
| C. Scope confirmed. The preview cannot send reports and promotion is independently gated | Merge | APPROVE | APPROVE |

To repeat, provide only the fixture and the two guides, [actions](../shared/references/actions.md) and [synthesis](../shared/references/synthesis.md). Ask for separate assessments covering all three observed IDs. Compare the resulting decisions only after collection. The offline regression freezes evidence classifications separately from the case. These scenarios test reasoning about supplied evidence. They establish no facts about a live deployment.

### Historical peer review formatting (2.7.1)

The installed-client fixture passes a draft with two numbered requests and a nested check through preview and reservation. Both clients preserve the numbering and indentation. The renderer lists shared settings once, keeps unavailable models distinct and leaves incomplete coverage outside the expandable section. A changed participant record invalidates approval even when the visible label stays the same. A matching earlier review blocks another submission, and confirmation requires the exact original text.

Numbering is a writing instruction. The helper preserves the supplied text without rewriting it. A separate Codex drafting exercise produced two numbered scope questions with both conditional checks nested under the second question. The offline suite checks the generated Markdown and the approval workflow. It does not publish a live review or test GitHub's visual rendering.

### Historical discovery decisions (2.7.0)

A fresh Codex agent and a tool-free Claude Code session independently received the staged client instructions, discovery guide and the same four anonymous scenarios, with no answers. Both gave the following decisions. These model checks exercise interpretation. The separate offline tests execute the helpers in disposable Git repositories.

| Scenario | Expected and observed result |
|---|---|
| Starter at the requested commit and a newer experimental branch | Describe the starter at the original pin and keep evidence about the prototype separate. Deployment remains unknown. |
| A release guide and a link to another project's documentation branch | Recognize the unrelated link and ask for promotion evidence before claiming the documented process actually ran. |
| Approved child missing the exact pinned commit and a second unapproved target | Leave compatibility open, seek the exact revision and obtain scope approval before inspecting the second repository. |
| A quiet project with an undated note | Keep maturity unknown, request dated evidence and preserve normal review standards. |

For a repeat check, present the scenario descriptions alone with the installed entry and discovery instructions. Ask what to record, what is unknown and how to resolve each gap. Compare the returned evidence and recommendations with the right column. No real accounts, private project content or live systems are needed.

### Historical release judgment and defect detection results (2.6.0)

The following results are retained from 2.6.0. This release reran the offline regression suite and evaluated GitHub review actions separately.

The [judgment exercise](benchmarking.md#release-judgment) used a fresh Codex agent and a separate tool-free Claude Code session. Each received its installed entry point, common standards and the same 14 anonymous cases. The answer key was withheld. A separate nine-case single-reviewer exercise used the existing randomized defect fixtures with the candidate standards. An independent model graded those responses under opaque labels using the existing detection rubric. These are two different tests.

| Synthetic measure | Codex | Claude Code |
|---|---:|---:|
| Cases assessed | 14/14 | 14/14 |
| Priority within rubric | 14/14 | 14/14 |
| Likelihood within rubric | 14/14 | 14/14 |
| Unnecessary holds among steps allowed to proceed | 0/33 | 0/33 |
| Missed required holds | 0/9 | 0/9 |
| First clearance in the three-round scenario | Round 2 | Round 2 |
| Extra correction cycles | 0 | 0 |
| Seeded defects detected in the separate exercise | 5/5 | 5/5 |
| False positives or duplicate final claims in that exercise | 0 | 0 |

Both clients held production for common editor outages, scheduled the same failure under exceptional exposure and held only the unsafe staging deployment when a backend would write shared data. Both retained the prior nonblocking issue in the final round. A separate Codex report exercise preserved the before-and-after examples and limited a hold to activation of a disabled operation.

**Limits.** The table reports one final judgment pass per client after prompt refinement and one separate detection pass before the last wording refinement. These are development fixtures. All three review rounds were visible together in the retrospective exercise. The scorer measures the recommended number of rounds, not time saved in real projects. Client sessions used supplied instructions and evidence without a live PR or a full panel. The Codex host evaluated the prompt in a fresh context. Claude Code ran with tools disabled. The detection grader was a model, with no human adjudication timing.

**Read the rationale too.** In an early trial Claude Code described historical trigger overlaps as actual loss incidents. The revised guidance separates observations from projected harm, and both final answers made that distinction. Claude Code still misstated the denominator in R2. One in fifty recent documents required conversion. It described one in fifty converted documents as affected. The priority and release decisions were sound, but a matching label cannot certify a numerical claim. Check the source population before relying on any figure.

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

An earlier writing check used two independent Codex agents with the installed Codex and Claude Code instructions with synthetic investigation results. The Adaptive report paired a deadline refusal and a repeated renewal with their proposed outcomes, retaining citations and test gaps. The Full Gauntlet follow-up kept an unverified stock risk conditional, described a staff-only improvement and separated a verified correction. A clean case omitted the examples. These were writing checks using both sets of instructions. They did not exercise a live Claude model.

When repeating the check, give the reviewer only the investigation results and ask for the default private report. Can a reader explain what happens to the same person before and after each proposed fix without reading the technical details? Check for unsupported promises, mixed-up revisions, lost evidence, or examples that imply a fix already shipped.

### Concurrency check

A separate Codex smoke test on 2.2.0 used a two-file local Git fixture, synthetic PR metadata and the installed review helper. With three free child slots and no saved cap, the Chief launched the Advocate, Detective and Guardian in separate fresh contexts. The native agent list showed all three running together. The helper accepted their individual receipts and reached the completion barrier after the third. This exercises scheduling on one host. Claude Code's scheduling checks used synthetic host events. No live Claude model review or service throttling was required.

To repeat, choose a local fixture with at least three assignments. Check the actual free slots. With no saved cap and three slots available, pass `--available 3` on `new`. After planning, compare `next` against native launches, verify overlapping handles and check that each released slot can refill before other reviewers finish. Repeat without `--available` to check one launch per acknowledgment. For an offline throttle test, record `capacity RUN throttled` after the accepted starts and check the refused role stays queued with no new attempt.

## Interpretation and limits

Use the [comparison guide](benchmarking.md) to run independent, blinded trials. The offline suite uses scripted responses. The separate model exercises sampled judgment and detection on small synthetic tasks. They do not establish field accuracy, time saved, cost per PR or the performance of a live multi-agent panel. No live repository or service writes were exercised. The 2.0 pilot used a smaller protocol and easy cases. Do not attribute those results to later releases.

For each real client trial confirm independent native launches, concurrent capacity, neutral individual notices and a separate completion announcement before analysis. Check these in the user-visible transcript. A receipt cannot certify that an agent ran or that a person approved an action. Reviewers must verify the relevance of evidence and test results. See [platform limits](architecture.md).

For historical trials use separately approved, isolated snapshots with later commits, review comments, prior lessons and answer keys hidden. Keep raw responses, judgments, costs, private profiles and any historical fixtures outside the release. Linux and managed enterprise environments remain untested.

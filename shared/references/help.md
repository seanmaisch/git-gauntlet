# Git Gauntlet commands

Use these commands in chat. Replace angle brackets with your values and omit optional parts in square brackets. Help works before setup. Editing code, publishing or pushing always requires separate approval for each PR.

## Help

- `git-gauntlet help [topic]` — List commands or explain a topic. **Read only.**
- `git-gauntlet version` — Show this installation's version. **Read only.**

Try `git-gauntlet help review`, `git-gauntlet help profile`, `git-gauntlet help learn`, `git-gauntlet help knowledge` or `git-gauntlet help replay`. Use `-h` or `--help` before or after a command. Use `--version` for the version alone. You can also ask “What commands are available?” or “How do I learn from a fix?”

## Review

- `git-gauntlet <PR URL>` — Review one change with the saved depth. **Saves a private run.**
- `git-gauntlet full <PR URL>` — Ask every relevant specialist and challenge the result. **Saves a private run.**
- `git-gauntlet follow-up <PR URL>` — Recheck an updated change against a previous review. **Saves a private run.**
- `git-gauntlet <URL 1> <URL 2> as one linked change` — Check both sides of a change and rollout order. **Saves a private run.**

Adaptive is the initial default. It checks requirements, correctness and regressions, adding specialists as needed. Full Gauntlet can take longer. For a follow-up supply the same linked URLs. Without a compatible verified run, start fresh.

Both modes weigh impact, likelihood, confidence and urgency. The report distinguishes merge, staging and production decisions where relevant. It explains what must wait, what to test and what can follow later. Follow-ups keep unchanged nonblocking items brief.

For each PR the Chief pairs the merge decision with a recommended GitHub action, the reason and any approval conditions. Authors, direct contributors and other ineligible reviewers get `COMMENT` only. For eligible independent reviewers, a safe, adequately validated merge with complete coverage warrants `APPROVE`, even with optional feedback. A verified defect requiring a fix before merge warrants `REQUEST_CHANGES`. Use `COMMENT` for informational feedback or when material uncertainty, incomplete coverage or insufficient validation prevents approval without establishing a merge blocker. Follow-ups reassess each PR.

The Chief automatically prepares a private preview with that event. The main review opens with the PR author's GitHub mention. Inline comments name the reviewers who raised each issue. Drafts number distinct requests and nest supporting details. Expand the reviewer count in the GitHub disclosure to see names and settings. The approval preview includes the complete text. Submission requires explicit authorization of that preview. Changing the event, feedback, attribution, participants, target or commit requires a new preview and authorization.

A review reads approved repositories, can refresh verified facts and saves a private review record. It leaves the PR untouched. Concurrency is automatic unless capped. Try `git-gauntlet full <PR URL> use at most 3 concurrent reviewers` for one review.

## Profile

- `git-gauntlet setup` — Choose identities, history and repositories. **Saves a private profile after confirmation.**
- `git-gauntlet profile` — Inspect workspace settings. **Read only. Changes require approval.**
- `git-gauntlet profile context <owner/repo>` — Inspect local branch tips and pinned submodules of an approved project. **Read only.**
- `git-gauntlet refresh profile <slug>` — Recheck facts in approved repositories. **Updates stored facts.**

Start with `git-gauntlet setup`. You can skip online suggestions. Discovery needs your approval for each new repository. Use `git-gauntlet refresh profile workspace-slug` with the workspace you chose.

Profile status includes project maturity where supported and next checks for discovery limitations. Context keeps alternate branches separate from the scanned revision. No branches are switched and no submodules are fetched.

To change a saved preference ask “Restore automatic concurrency for this workspace.” Confirm before saving, forgetting information or resetting a profile. Both clients can share the same local profile.

## Learn

- `git-gauntlet learn <fix URL> [--original <URL>]` — Investigate what a fix teaches us. **Saving a lesson requires approval.**
- `git-gauntlet feedback <run ID>` — Revisit a missed issue or mistaken finding. **Saving a lesson requires approval.**

Try `git-gauntlet learn <fix URL> --original <URL>` when you know where the issue started. A fix alone cannot establish that a reviewer missed it. A verified earlier run is required for attribution. Inspect the proposed question and evidence before saving it. Sharing requires a separate decision.

## Knowledge

- `git-gauntlet knowledge` — List trusted sources for this workspace. **Read only.**
- `git-gauntlet knowledge connect` — Preview a source at a specific commit. **Saving or updating a connection requires approval.**
- `git-gauntlet knowledge validate` — Check a proposed rule file without enabling it. **Read only.**
- `git-gauntlet knowledge propose` — Draft a team rule privately. **Writing or sharing requires approval.**
- `git-gauntlet knowledge audit` — Find stale or overlapping rules and check selected reviews. **Read only.**

Try `git-gauntlet knowledge audit` to find questions worth revisiting. Choose the target repository and explicitly select any past runs. An audit never retires a rule. Connecting an approved source pins its revision until you approve another.

## Replay

- `git-gauntlet replay` — Test whether a question helps catch mistakes. **Exporting source and running models require approval.**

Try `git-gauntlet replay` with an approved lesson. Prepare the earlier change, a safe example and a different example of the same risk. Compare the earlier version, the current version and the current version with the question. A human grades the answers without seeing the method labels.

The operator runs the clients separately. Approved exports contain plaintext code outside your profile. Agree on access, cost and cleanup first. Results never activate a rule automatically.

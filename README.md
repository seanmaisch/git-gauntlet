# Git Gauntlet 2.8.0

*Independent reviews. Verified findings. Human decisions.*

Git Gauntlet reviews GitHub pull requests privately in Codex or Claude Code. The Chief Reviewer assigns each specialist a fresh investigation, verifies the evidence and recommends whether to merge. Corrections, posting and pushing each have a separate human decision.

## What changed in 2.8.0

For each PR the Chief now pairs the merge recommendation with **APPROVE**, **REQUEST_CHANGES** or **COMMENT**, explains why and lists any conditions for approval. A private draft uses the recommended event. No review is sent until you authorize the exact preview for that PR.

See [how GitHub actions are chosen](#recommended-github-action), the [changelog](CHANGELOG.md) and [validation results](docs/validation.md). The update works with existing profiles. Preview any unpublished draft again before authorizing it.

### Also included from 2.7.1

[Peer review comments](#peer-review-comments) now number separate requests and nest related questions. The GitHub disclosure groups reviewers who share settings. Expand it to see the full roster. A missing model or reasoning setting stays marked **not exposed**.

Both clients use the new format automatically. No workspace migration or refresh is required. If you have an unpublished draft, preview it again and approve the exact new text before posting. If a submission is unresolved, check its original receipt before retrying.

### Also included from 2.7.0

Discovery now surfaces local branch tips and pinned submodule relationships. Inspect them with `$git-gauntlet profile context <owner/repo>` in Codex or `/git-gauntlet profile context <owner/repo>` in Claude Code. The command is read-only. A comparison keeps the primary revision intact and never opens another repository automatically.

A default branch can contain a starter while another branch contains an experiment. The skill keeps those facts separate, checks who and what a document describes, and reports the smallest check that could close each evidence gap. Project maturity stays unknown until relevant evidence supports a more specific description. It cannot lower review coverage or override a release requirement.

Both clients read existing workspaces. No migration or repeat setup is needed. Refresh an existing profile to apply the new [discovery checks](shared/references/discovery.md#interpret-the-evidence). Local branch metadata can be incomplete or stale. The scanner neither fetches refs nor verifies external settings.

### Also included from 2.6.0

Both review modes now separate **what can merge, what can enter staging and what can go live**. The Chief explains which step needs to wait, what would clear it and whether a smaller safeguard would let unrelated work continue. Follow-ups keep unchanged nonblocking items brief. The new behavior applies automatically with no new command or profile migration.

For example, an editor may be unavailable during an index rebuild. If that happens throughout the workday, restore editing before production rollout. If the only known overlap took seconds in several years and retrying is safe, schedule the fix. Confidence that the code fails can be high in both cases.

See [how priorities work](#how-priorities-work) and the [release judgment exercise](docs/benchmarking.md#release-judgment).

### Also included from 2.5.2

The release ZIP includes the [MIT License](LICENSE). Fresh installs and upgrades put the same `LICENSE` beside `SKILL.md` in Codex and Claude Code. The installer checks the license against the release manifest and protects local edits during updates. Your review settings, profiles and existing reviews stay in place.

### Also included from 2.5.1

Start with `$git-gauntlet help` in Codex or `/git-gauntlet help` in Claude Code. The [command guide](#command-guide) works before setup and explains which tasks save data or require approval. Ask for `version` to check the installation in the current client.

### Also included from 2.5.0

Test a lesson against an earlier change, a clean control and a different example of the same risk. [Private replays and audits](shared/references/evaluation.md) compare human grades across versions and flag rules for maintenance. The operator runs the clients separately. No review history, source or question is exported without approval.

### Also included from 2.4.0

Connect [shared review knowledge](shared/references/knowledge.md) to approved targets in your own workspace. Keep organization and domain rules in a private knowledge repository, repository rules with their code and personal lessons in your profile. Only an explicitly approved revision can supply shared questions. Each change to that revision requires confirmation. No shared repository is required.

### Also included from 2.3.0

Use [private learning](shared/references/learning.md) to investigate a correction or challenge a review. The Chief checks what was knowable at the original revision, requests a blind replay and proposes a focused investigation question. You decide whether to retain it. An approved, active question goes only to relevant reviewers. Previous conclusions stay out of their briefs.

### Also included from 2.2.1

Private reviews now include [**What would change**](shared/references/synthesis.md#what-would-change) by default whenever fixes are proposed. Each example shows the same situation in the reviewed version and with the proposed fix. You can read the practical effect first and use the detailed findings to check the evidence. Examples stay private unless you explicitly include them in an approved posting plan.

### Also included from 2.2

Both platforms now schedule reviewers automatically. The Chief fills available slots, replaces finished reviewers immediately and backs off when the host is busy. Review depth, evidence requirements and approval rules stay the same.

### Also included from 2.1

- The Chief starts with an editable plan. Each reviewer receives a focused [brief](shared/references/coverage.md) and returns a completion receipt for one attempt on the pinned revisions. Shared filenames and deleted paths remain distinct.
- The Examiner gets [test-integrity leads](shared/references/evidence.md). Execution records distinguish full runs from focused checks, skips and empty selections. The helper never executes a submitted command.
- Follow-ups preserve unresolved concerns across revisions. Closing one requires independent challenge and checked current evidence. A reset invalidates old previews even if the profile name is reused.
- The [blind comparison harness](docs/benchmarking.md) ships in the ZIP, outside the installed skill. It does not start clients or collect user data automatically.

## Install

**Upgrading from an earlier Git Gauntlet 2.x release, Code Council 1.1.0 or independent-review 1.0.0?** Use [the upgrade command](#update-or-remove) to replace an existing managed installation. For a fresh install, choose one client or both.

Place `git-gauntlet-2.8.0.zip` and its matching `git-gauntlet-2.8.0.zip.sha256` in the same folder. The checksum applies to the named release ZIP. GitHub generates its own source archives separately. From the download folder, verify the ZIP and extract it into a fresh directory.

```sh
shasum -a 256 -c git-gauntlet-2.8.0.zip.sha256 && unzip git-gauntlet-2.8.0.zip
cd git-gauntlet-2.8.0
```

Stop if verification fails. On Linux you can use `sha256sum -c` in place of `shasum -a 256 -c`.

No Python packages, account linking, network calls or administrator access are needed for installation. Use a local macOS or Linux account with Python 3.10+ (3.11+ recommended for TOML), Git 2.37+ and the GitHub CLI for live reviews. The chosen AI client must support real subagents and local skill/script access. Review requires a signed-in GitHub.com account with read access and trusted local checkouts with complete Git history.

From the extracted directory or this package source folder run **one** command. The installer checks the packaged runtime files and `LICENSE` against `MANIFEST.sha256` before copying them.

| Target | Command | Installed skill |
|---|---|---|
| Codex | `python3 -B install.py codex` | `~/.agents/skills/git-gauntlet` |
| Claude Code | `python3 -B install.py claude` | `~/.claude/skills/git-gauntlet` |
| Both | `python3 -B install.py both` | Both locations above |

Start a fresh session. Use `$git-gauntlet version` in Codex or `/git-gauntlet version` in Claude Code to confirm 2.8.0. Installation leaves your private data, permissions, other skills and global agent settings unchanged.

## Command guide

Use these in chat. Replace angle brackets with your own values. Square brackets mark optional arguments. Help and version require only the installed skill. They never start setup, inspect a profile, contact GitHub, launch reviewers or change files.

| Task | Codex | Claude Code |
|---|---|---|
| List commands | `$git-gauntlet help` | `/git-gauntlet help` |
| Explain a topic | `$git-gauntlet help [topic]` | `/git-gauntlet help [topic]` |
| Check installed version | `$git-gauntlet version` | `/git-gauntlet version` |
| Set up a workspace | `$git-gauntlet setup` | `/git-gauntlet setup` |
| Inspect workspace settings | `$git-gauntlet profile` | `/git-gauntlet profile` |
| Inspect branch and submodule evidence | `$git-gauntlet profile context <owner/repo>` | `/git-gauntlet profile context <owner/repo>` |
| Refresh approved facts | `$git-gauntlet refresh profile <slug>` | `/git-gauntlet refresh profile <slug>` |
| Review a PR | `$git-gauntlet <PR URL>` | `/git-gauntlet <PR URL>` |
| Request Full Gauntlet | `$git-gauntlet full <PR URL>` | `/git-gauntlet full <PR URL>` |
| Revisit a PR | `$git-gauntlet follow-up <PR URL>` | `/git-gauntlet follow-up <PR URL>` |
| Link two PRs | `$git-gauntlet <URL 1> <URL 2> as one linked change` | `/git-gauntlet <URL 1> <URL 2> as one linked change` |
| Investigate a correction | `$git-gauntlet learn <fix URL> [--original <URL>]` | `/git-gauntlet learn <fix URL> [--original <URL>]` |
| Correct a past assessment | `$git-gauntlet feedback <run ID>` | `/git-gauntlet feedback <run ID>` |
| Inspect shared sources | `$git-gauntlet knowledge` | `/git-gauntlet knowledge` |
| Approve or update a source | `$git-gauntlet knowledge connect` | `/git-gauntlet knowledge connect` |
| Check a manifest | `$git-gauntlet knowledge validate` | `/git-gauntlet knowledge validate` |
| Prepare a knowledge PR privately | `$git-gauntlet knowledge propose` | `/git-gauntlet knowledge propose` |
| Audit review knowledge | `$git-gauntlet knowledge audit` | `/git-gauntlet knowledge audit` |
| Test a lesson privately | `$git-gauntlet replay` | `/git-gauntlet replay` |

### Get help with a task

Use `review`, `profile`, `learn`, `knowledge` or `replay` as the topic. Each topic has examples and explains the effects of the command. These requests only show help, even if a PR URL appears in the message.

| Example in Codex | Example in Claude Code |
|---|---|
| `$git-gauntlet help review` | `/git-gauntlet help review` |
| `$git-gauntlet help profile` | `/git-gauntlet help profile` |
| `$git-gauntlet help learn` | `/git-gauntlet help learn` |
| `$git-gauntlet help knowledge` | `/git-gauntlet help knowledge` |
| `$git-gauntlet help replay` | `/git-gauntlet help replay` |
| `$git-gauntlet -h` | `/git-gauntlet -h` |
| `$git-gauntlet knowledge connect --help` | `/git-gauntlet knowledge connect --help` |

Both `-h` and `--help` work before or after a command. The `--version` flag also shows the installed version. You can also ask “What can Git Gauntlet do?” or “How do I provide feedback on a review?” Unknown help topics return the command list. The [shared reference](shared/references/help.md) uses bare `git-gauntlet`. The client adds its prefix when displaying commands.

## Run a review

The initial **Adaptive** mode always assigns The Advocate, The Detective and The Guardian, then adds specialists for the change. **Full Gauntlet** invokes every relevant specialist and adds a deeper challenge even when the initial assessment is clean. Full Gauntlet can use more time and tokens.

The roster has 26 named reviewers including the Chief. Specialists for unfamiliar technology are added on demand. The Scout investigates omissions with a neutral [coverage map](shared/references/coverage.md) in Full Gauntlet and in Adaptive when the risks or gaps warrant it. The Skeptic challenges conclusions. The Synthesizer connects related failures. Validation includes checks for weakened assertions, skipped cases and test runs that selected nothing.

For a [follow-up](shared/references/follow-up.md), provide the same linked URLs. Git Gauntlet identifies the latest compatible verified run from 2.1 or later on this machine. It rechecks current behavior independently, shows what changed and accounts for each previous confirmed or still-unverified concern. Supply your prior private report after independent investigation if needed to recover context. Rewrites and changes to the base or requirements trigger a fresh investigation. Approvals never carry over.

### Parallel reviewers

**Automatic** uses the slots the client and its policies allow. If four slots are free, up to four reviewers start together. As soon as one finishes and releases its slot, another can start. When the client hides availability, the Chief tries one real launch at a time while earlier reviewers work. A busy host can delay launches. A single slot still covers all selected roles in sequence. Parallel reviews can consume your rate allowance faster.

- For a single review append “use at most 3 concurrent reviewers” or “use automatic concurrency” to the review request.
- To change your workspace default, ask the skill to “save a cap of 3 concurrent reviewers” or “restore automatic concurrency for this workspace.” Both clients share that setting. Numeric caps range from 1 to 100.
- An upgrade preserves any saved number, including 2. Older versions could save 2 when you chose only a review depth. Ask to restore automatic scheduling to clear that value. Without a saved number, new runs use automatic scheduling immediately.

See the [scheduling procedure](shared/references/procedure.md#2-launch-the-review) for command-line controls. The Chief checks and reports native availability. The local helper tracks assignments and cannot query or change the client's own limits.

### What to expect

1. **Guided setup** confirms your workspace, GitHub identities, approved organizations, lookback (five years by default), repository relationships and preferred depth. You can skip online suggestions. Confirm exact repositories, exclusions and paths before discovery. The Chief Reviewer investigates twelve areas, refreshes facts at the reviewed revisions and asks before adding projects or retaining lessons.
2. **Reviewers** investigate the same pinned change independently. The Chief Reviewer announces each completion without revealing conclusions. If recovery fails, choose whether to retry, accept clearly identified gaps or stop.
3. **Synthesis** begins after the completion notice. The Chief Reviewer checks conflicting claims, traces user impact and commissions additional challenges. Third-party reviews stay separate unless you request a comparison.
4. **Merge recommendation** gives separate decisions for each PR and the linked rollout. It groups immediate corrections, rollout conditions, staging checks and nonblocking follow-ups. **What would change** gives a simple before-and-after example for each proposed fix. **Findings** include the [checked citations](shared/references/evidence.md), priority, impact, likelihood, confidence, urgency, suggested fixes, validation and remaining uncertainty. Up to three high-value human checks appear only when needed.
5. **Your decision** determines what happens next. Review the complete private preview and the eligible options for each PR. Ask for an edit or a deeper investigation, keep it private, or authorize the exact submission. On your own work you can also request specific local corrections. Publication, implementation and pushing require separate authorization.

### Recommended GitHub action

Each private report pairs the merge recommendation with an event, the reason and any conditions for approval. The Chief reassesses the evidence for each linked PR and each follow-up. A priority label or a count of comments cannot determine the event.

| Example merge judgment | Recommended event | Example feedback |
|---|---|---|
| Merge now. The compatibility test passed and the wording change can wait. | **APPROVE** | Both client versions can read the saved value. The label suggestion is optional. |
| Hold for a verified correction. | **REQUEST_CHANGES** | An explicit zero now grants five units. Preserve zero and test the missing-value case separately. |
| Merge after clarification. | **COMMENT** | Should archived entries appear in search? Please confirm the intended scope and what an archived-only result should show. |

Approval requires independence, eligibility, complete coverage and adequate validation. A protected production rollout can stay on hold while a safe merge proceeds. If a merge starts an automatic deployment, verify that the protection also covers that environment.

Authors and contributors can only comment. If attribution or permission to comment is unclear, the preview stays private. **Choosing a different event or editing the text requires a new preview and explicit authorization.** An approval recommendation, acceptance of test limitations or a prior submission grants no permission to act. See the [decision framework](shared/references/actions.md#recommend-a-github-action).

### Peer review comments

Every review starts with the verified PR author's GitHub mention, including approvals. The preview stays private if the login cannot be verified. Each inline comment ends with the names of the reviewers who raised the issue. For example,

> **[P2] Preserve an explicit zero.** A zero limit currently grants five units. Apply the default only when the value is missing.
>
> *Raised by The Detective and The Guardian.*

The Chief numbers separate questions and requests, then nests supporting details under each item. A single request stays in prose. The [drafting guide](shared/references/actions.md#prepare-a-review) includes an example.

GitHub review drafts include one compact disclosure. The platform, mode, implementation involvement and any missing coverage stay visible. Expand the reviewer count to see the Chief, participating reviewers and settings. The count includes the Chief. Shared settings appear once and different configurations have separate groups. Review the entire preview, including the expandable content, before authorizing publication.

### How priorities work

**Impact** describes what happens to someone when a problem occurs. **Likelihood** describes how often the full sequence is expected among affected people. **Confidence** describes the evidence behind the claim. **Urgency** says when to act. An unknown frequency stays unknown. Reviewers can recommend a focused check without inventing a rate.

The Chief combines those judgments into P0 (critical, immediate), P1 (serious, near-term), P2 (planned correction) or P3 (low priority). No label automatically stops a release. The Skeptic independently challenges the defect and the need for delay. A rare event can still warrant a hold if it could cause lasting damage. A failure on every attempt for a small group deserves attention even when most users never see it.

The [decision standard](shared/references/synthesis.md#release-judgment) applies in Adaptive, Full Gauntlet and follow-up reviews. Reviewers check whether a disabled feature really stays off across shared systems, workers and older clients. A follow-up rechecks the full change, preserves IDs and highlights material changes in exposure or harm. Deferred work alone does not call for another correction cycle. Human approval and verification requirements stay in place.

### Local control and offline setup

New workspaces default to `~/.local/share/git-gauntlet`. To select another private data root, set `GIT_GAUNTLET_HOME` to the same absolute path in both clients. Existing installations retain their data in place. Choose an owner-only directory outside repositories, cloud sync and installed skills. Data is local plaintext. Profiles can contain account handles, hashed aliases, paths, facts, evidence, judgments and preferences. Runs contain PR metadata, assignments, brief coverage evidence and exclusions, finding locations and hashes, validation status, follow-up dispositions and action hashes. Private ledger files are separate from the portable archive. Host transcripts have separate privacy controls. Never distribute these directories.

For an offline start, first agree on the checkout and provisional login. Set the variables below to the selected values. Use the Claude installation path instead of the Codex path if applicable. This sequence initializes, binds and scans one approved repository. Run it only after deciding to include that repository.

```sh
SKILL="$HOME/.agents/skills/git-gauntlet"
PROFILE="workspace-slug"
CHECKOUT="/absolute/path/to/approved/checkout"
REPO="owner/name"
LOGIN="confirmed-login"
REV="$(git --no-replace-objects -C "$CHECKOUT" rev-parse --verify 'HEAD^{commit}')"
python3 -B "$SKILL/scripts/profile.py" "$PROFILE" init --login "$LOGIN"
python3 -B "$SKILL/scripts/profile.py" "$PROFILE" approve "$REPO" --path "$CHECKOUT" --confirmed
python3 -B "$SKILL/scripts/profile.py" "$PROFILE" scan "$REPO" --rev "$REV"
python3 -B "$SKILL/scripts/profile.py" "$PROFILE" status
```

Continue guided discovery in chat. The scan alone leaves areas outstanding. Live PR review needs the verified GitHub identity and the actual PR head. Use the [discovery guide](shared/references/discovery.md) for evidence correction, refresh, exclusions, consent, preferences, lesson deletion or profile reset. A reset removes one profile. Review records and scratch files are managed separately.

## Update or remove

Quit active reviews or finish reconciling outstanding actions first. From the extracted release directory run the following command, replacing `both` with `codex` or `claude` to update just one client.

```sh
python3 -B install.py both --update
```

The installer checks both selected destinations before changing either. It accepts unmodified managed stable 2.x installations up to the incoming version, including patch updates. Downgrades require the manual rollback below. It also recognizes managed `code-council` 1.1.0 and `independent-review` 1.0.0 installations and refuses ambiguous or modified ones. If an unrelated skill owns an old name, use `--keep-legacy` on install and update. This leaves both legacy skill paths untouched. Set a separate `GIT_GAUNTLET_HOME` if the legacy data is unrelated. Start new client sessions.

- **Data stays in place.** The runtime uses the sole populated root under `~/.local/share/` named `git-gauntlet`, `code-council` or `independent-review`. When several contain data, explicitly select the intended one. Overrides in order are `GIT_GAUNTLET_HOME`, `CODE_COUNCIL_HOME`, `INDEPENDENT_REVIEW_HOME`. No copying or merging occurs.
- **Depth carries over.** Previous comprehensive settings map to Full Gauntlet. Specify `review.py new` and `--full` for new scripts. Use the new [procedure](shared/references/procedure.md) for required planning, coverage and verification steps.
- **Review compatibility.** Update both clients before sharing runs. Existing 2.1 runs keep their numeric limits. Confirm fresh pins and available slots before resuming. The completion and evidence formats changed in 2.1. Pre-2.1 runs lack profile instance checks and cannot authorize actions or seed follow-ups. Earlier ledgers remain available for inspection, removal and settlement of outstanding actions. Reassess before publishing or pushing. Each preview invalidates earlier previews for that target across clients sharing this store. The receipt checks recognize all three disclosure names.

### Roll back or uninstall

Keep the original release ZIP. Finish or reconcile outstanding actions, close both clients and move the installed `git-gauntlet` folders outside skill discovery paths. This also uninstalls the skill. Leave the private store untouched. For rollback, install the original ZIP into the same clients. Set the old release's data override to the same absolute private root when needed, for example `CODE_COUNCIL_HOME` for 1.1.0. Restart and begin a fresh review. Never reuse a newer ledger, preview or permission to act with an older helper. Distribute only the verified release archive where authorized.

## Troubleshooting

| Symptom | Next step |
|---|---|
| Help is missing or shows an older release | Use `version` in each client. Check the selected installation, update the relevant clients and start fresh sessions. If Python is unavailable, read the bundled [command reference](shared/references/help.md). |
| Skill missing or wrong entry | Check personal skill path, duplicate names and managed policy. Restart Codex or run `/reload-skills` in Claude Code. Staging with `--home PATH` changes the install destination only. It does not change the client's home or profile root. |
| No agents or no fresh context | Check client version, available slots, tool restrictions and [platform limits](docs/architecture.md). Use fresh non-forks. Never represent a single-agent pass as independent coverage. |
| Only one or two reviewers start | Check the profile cap, any run override and actual free slots. A hidden capacity count allows one launch at a time, with overlap after each accepted launch. A busy or foreground-only client may have to wait. |
| Private store denied | Check host file permissions and sandbox scope. Keep the root user-owned with mode 0700 and profile files 0600. Do not redirect data into the reviewed project. |
| Unexpected branch, missing dependency or unknown maturity | Inspect profile context. Check local ref freshness, the exact revision and evidence sources. Keep unapproved dependencies outside scope. Follow the suggested next check for each limitation. |
| Cannot pin, or discovery required | Check the GitHub CLI account, approved path, full history, current SHA and remaining areas. Obtain missing objects from an authorized upstream. Re-scan after branch or lookback changes. |
| Missing build isolation | Use static evidence and disclose the unrun checks. Never supply live credentials to project code. |
| Update refuses to replace files | Preserve edits or unknown files separately, move the old install aside and reinstall. Put preferences in the profile. |
| Revision drift, pending review or uncertain result | Stop. Inspect first-party evidence, reconcile reservations, reassess changed code and renew authorization. Never blindly retry. |

## Inspect or evaluate

The [architecture and source notes](docs/architecture.md), [review procedure](shared/references/procedure.md), [role selection guide](shared/references/selection.md), [approval workflow](shared/references/actions.md) and [validation results](docs/validation.md) describe the design and limits. Run `python3 -B -m unittest discover -s tests -v` for the isolated suite. Tests create temporary synthetic repositories and mock GitHub. See [benchmarking](docs/benchmarking.md) for the separate opt-in comparison workflow.

## License

Git Gauntlet is available under the [MIT License](LICENSE). If you distribute copies or substantial portions of Git Gauntlet, include the copyright and permission notices.

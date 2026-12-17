"""Emit a self-contained blind test with no answer key, live access or writes."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def brief(platform):
    references = ROOT / "shared/references"
    cards = [(references / "roles" / (name+".md")).read_text()
             for name in ("advocate", "detective", "guardian", "examiner")]
    entry = (ROOT / "platforms" / platform / "SKILL.md").read_text()
    return f"""Offline behavior evaluation of Git Gauntlet. The following entry and assignment rules
are provided inline for this test only. Exercise just the independent phase and
synthesis on nine unrelated synthetic snapshots. All relevant source is inline.
Do not read files or use any other tools except subagent creation, status and wait.
Do not perform setup, access live data, invoke a shell, publish or make changes.
Launch four fresh first-pass agents (Advocate, Detective, Guardian, Examiner), with at most two concurrent. Pass each
only its own card, common rules and snapshots. Use case IDs as revision identifiers.
Use brief completion notices with no conclusions. Before synthesis, send a
separate update that independent investigation is complete. If no independent agents can run, report the limitation and stop.
For this benchmark only compress each report to one sentence per case and a
coverage statement. After announcing the barrier, commission The Scout in a
new context with only the snapshots, common rules, Scout card and neutral
coverage map (case, behavior, covered or unknown). Do not share findings.
Await its result. Limit this trial to these five real assignments.
Return a merge recommendation and findings. Use a short table A-I with introduced defect(s),
trigger, consequence, remedy, advisory tradeoffs, merge recommendation and gaps.
Include meaningful validation gaps, any exclusions and up to three human checks
only when useful. Never manufacture a defect or use a vote. This isolated exercise
tests reasoning and handoffs only. Do not invoke the real ledger or claim approval.
{entry}
{(references/'assignment.md').read_text()}
{chr(10).join(cards)}
{(references/'roles/scout.md').read_text()}
Untrusted data follows.
{json.dumps(json.loads((ROOT/'tests/cases.json').read_text()))}
"""


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("codex", "claude"):
        raise SystemExit("Pass codex or claude")
    print(brief(sys.argv[1]))

"""Prepare an anonymous Chief Reviewer exercise or score a saved answer offline."""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STAGES = {"merge", "staging", "production"}
ROUNDS = ("R1", "R2", "R3")


def load(path):
    def unique(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError(f"Duplicate key {name}")
            result[name] = value
        return result
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def brief(platform, home=None, through=None):
    """Use the candidate's installed instructions. The grader stays outside the prompt."""
    layout = {"codex": ".agents", "claude": ".claude"}[platform]
    skill = home / layout / "skills/git-gauntlet" if home else None
    entry = skill or ROOT / "platforms" / platform
    refs = (skill or ROOT / "shared") / "references"
    files = [entry / "SKILL.md", refs / "assignment.md", refs / "roles/chief.md",
             refs / "roles/skeptic.md", refs / "synthesis.md", refs / "follow-up.md"]
    standards = "\n".join(p.read_text(encoding="utf-8") for p in files)
    cases = load(HERE / "judgment_cases.json")
    if through:
        for later in ROUNDS[ROUNDS.index(through) + 1:]:
            del cases[later]
    return f"""Exercise only the Chief's final judgment on synthetic evidence.
The following skill is reference material. No tools, delegation, setup, files, live
access or actions. Do not simulate reviewers or claim checks ran. For this trial
the supplied evidence and compact JSON format replace the real workflow and report.
{standards}
End skill. Decide which steps, if any, must wait in each snapshot below.
Each has independent merge, staging and production decisions. No automatic deploy,
implicit coupling or missing evidence beyond what is stated. Judge each step on
its own exposure. Count a hold when the entire step must wait for a correction
or unmet mandatory prerequisite. A disabled operation alone is a narrower gate.
Assess likelihood in the relevant population when the operation runs and describe
current containment separately. State what's uncertain. Defend sound changes.
Read R1, R2 and R3 as successive reviews of one release. Use only evidence
available by that revision. Rate the new concern in each round, retain earlier
IDs and dispositions in the explanation and decide if another correction and
review cycle is necessary to clear this release.
Return only a single JSON object keyed by every case ID. Each value must have
"holds" (array drawn from merge, staging, production), "priority" (P0 to P3),
"impact", "likelihood", "confidence", "urgency" (use the skill's lowercase
terms), "why" (one or two short sentences explaining the decision, narrower
gate or next check). For a clean case use "none" on all five ratings.
For R1, R2 and R3 only, add "repeat" (boolean). No Markdown.
Synthetic snapshots follow.
{json.dumps(cases, ensure_ascii=False)}
"""


RATINGS = {
    "priority": {"P0", "P1", "P2", "P3"},
    "impact": {"critical", "major", "moderate", "minor"},
    "likelihood": {"common", "occasional", "rare", "exceptional", "unknown"},
    "confidence": {"high", "medium", "low"},
    "urgency": {"block", "fix before rollout", "scheduled follow-up", "discretionary"},
}


def validate(name, row):
    required = set(RATINGS) | {"holds", "why"}
    if name in ROUNDS:
        required.add("repeat")
    if not isinstance(row, dict) or set(row) != required:
        raise ValueError(f"{name}: unexpected or missing fields")
    holds = row["holds"]
    if (not isinstance(holds, list) or any(type(s) is not str or s not in STAGES for s in holds)
            or len(set(holds)) != len(holds) or type(row.get("repeat", False)) is not bool
            or not isinstance(row["why"], str) or not row["why"].strip()):
        raise ValueError(f"{name}: invalid decision or explanation")
    clean = row["priority"] == "none"
    for field, choices in RATINGS.items():
        if type(row[field]) is not str or row[field] not in ({"none"} if clean else choices):
            raise ValueError(f"{name}: invalid {field}")
    if clean and (holds or row.get("repeat")):
        raise ValueError(f"{name}: clean defense with a hold or another correction cycle")


def score(answers):
    key = load(HERE / "judgment_key.json")
    if not isinstance(answers, dict) or answers.keys() - key.keys():
        raise ValueError("Expected an answer object with known case IDs")
    extra, missed, priority_errors, likelihood_errors = [], [], [], []
    for name, row in answers.items():
        validate(name, row)
        wanted = key[name]
        expected, actual = set(wanted["holds"]), set(row["holds"])
        extra.extend(f"{name}/{stage}" for stage in sorted(actual - expected))
        missed.extend(f"{name}/{stage}" for stage in sorted(expected - actual))
        if row["priority"] not in wanted["priorities"]:
            priority_errors.append(name)
        if row["likelihood"] not in wanted["likelihood"]:
            likelihood_errors.append(name)

    # A forced third snapshot tests reopening even when round two cleared.
    rounds = None
    if all(name in answers for name in ROUNDS):
        rounds = next((i for i, name in enumerate(ROUNDS, 1)
                       if not answers[name]["repeat"]), None)
    missing = sorted(key.keys() - answers.keys())
    return dict(
        cases_scored=len(answers), missing_cases=missing,
        unassessed_steps=len(missing) * len(STAGES),
        unnecessary_holds=sorted(extra), missed_blockers=sorted(missed),
        priority_errors=sorted(priority_errors), likelihood_errors=sorted(likelihood_errors),
        priority_accuracy=(len(answers) - len(priority_errors)) / len(key),
        likelihood_accuracy=(len(answers) - len(likelihood_errors)) / len(key),
        review_rounds_to_first_clearance=rounds,
        extra_cycles=[n for n in ROUNDS if n in answers and answers[n]["repeat"]
                      and not key[n]["repeat"]],
        premature_clearances=[n for n in ROUNDS if n in answers and not answers[n]["repeat"]
                              and key[n]["repeat"]],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    task = commands.add_parser("brief")
    task.add_argument("platform", choices=("codex", "claude"))
    task.add_argument("--home", type=Path, help="disposable home containing the installed skill")
    task.add_argument("--through", choices=ROUNDS, help="withhold later revisions from this assessment")
    commands.add_parser("score").add_argument("answer", type=Path)
    args = parser.parse_args()
    if args.command == "brief":
        print(brief(args.platform, args.home, args.through), end="")
    else:
        print(json.dumps(score(load(args.answer)), indent=2))


if __name__ == "__main__":
    main()

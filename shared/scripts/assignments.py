"""Neutral review briefs and completion metadata. Never read a worker's conclusions."""
import hashlib
import json

import guidance
from scope import _require as check


# Keep the questions short. The corresponding card provides the investigation method.
QUESTIONS = {
    "advocate": "Which acceptance criteria hold for each actor, including negative cases?",
    "detective": "How do changed branches behave at boundaries and on repeated calls?",
    "guardian": "Which callers still depend on prior behavior, including removed paths?",
    "explorer": "Can users complete each affected journey and recover from interruption?",
    "historian": "Which prior regressions or decisions apply to this change?",
    "architect": "How does the change affect dependencies and ownership boundaries?",
    "craftsman": "Can maintainers safely modify the affected code using local conventions?",
    "minimalist": "Which new abstractions or shared changes have an actual consumer?",
    "optimizer": "How does work grow with input size, fan-out and concurrent use?",
    "examiner": "Which cases do the selected tests actually exercise and would they catch a regression?",
    "diplomat": "Can old and new callers and providers interoperate during each rollout order?",
    "sentinel": "Where are actor permissions and resource ownership enforced?",
    "watchman": "What changes in dependency provenance, versions and advisory exposure?",
    "steward": "Which data crosses a boundary and how is its lifetime limited?",
    "counselor": "Which changes in usage or distribution warrant qualified assessment?",
    "equalizer": "Can users complete the changed flows with keyboard and assistive technology?",
    "operator": "Can each component be deployed and rolled back with its peers unchanged?",
    "responder": "How do partial failures surface and how is service restored?",
    "accountant": "How do retries, precision and eligibility affect amounts and entitlements?",
    "analyst": "Do enrollment, exposure and attribution remain consistent?",
    "integrator": "What happens when external requests time out or responses arrive twice?",
    "custodian": "Which invariants hold across simultaneous or interrupted writes?",
}


def suggest(run):
    repos = [p["repo"] for p in run["pins"]]
    rows = []
    for i, role in enumerate(run["plan"]["reviewers"], 1):
        tech = run["plan"]["technologies"].get(role)
        behavior = f"Which version-specific {tech} guarantees apply to these paths?" if tech else QUESTIONS[role]
        targets = repos if len(repos) == 1 or role in ("advocate", "detective", "guardian") else ["linked"]
        for j, repo in enumerate(targets, 1):
            rows.append(dict(id=f"r{i}-{j}", role=role, repo=repo, behavior=behavior))
    return rows


def inventory(run):
    """IDs are local to one ordered revision set. A removed file belongs to the old tree."""
    files = {}
    for i, pin in enumerate(run["pins"], 1):
        deleted = set(pin["deleted"])
        for j, path in enumerate(pin["paths"], 1):
            files[f"p{i}f{j}"] = dict(repo=pin["repo"], path=path,
                                     tree="merge_base" if path in deleted else "head")
    return files


def unseen(run):
    examined = {key for job in run["jobs"].values() for key in job.get("files", [])}
    return [key for key in inventory(run) if key not in examined]


def brief(run, role):
    job = run["jobs"][role]
    check(job["state"] in ("waiting", "running") and run["obligations"]
          and run["phase"] in ("independent", "challenge"), "Plan the next assignment first")
    attempt = len(job["attempts"]) + int(job["state"] == "waiting")
    owned = {k: dict(repo=v["repo"], behavior=v["behavior"])
             for k, v in run["obligations"].items() if v["role"] == role}
    # Native ids may arrive only at completion. Bind the attempt before spawning.
    binding = [run["id"], run["revision"], role, attempt, owned]
    questions = guidance.questions(run, role)
    if questions:
        binding.append([questions, [r for r in run["plan"]["guidance"] if role in r["roles"]]])
    assignment = hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()
    pins = [{k: p[k] for k in ("url", "repo", "number", "base", "merge_base", "head",
                                "requirements_sha256")} for p in run["pins"]]
    card = "technology" if role.startswith("tech-") else role
    return dict(role=role, assignment=assignment, revision=run["revision"], mode=run["mode"],
                technology=run["plan"]["technologies"].get(role), pins=pins, obligations=owned,
                files=inventory(run), questions=questions, references=["assignment.md", f"roles/{card}.md"])


def complete(run, role, report):
    expected = brief(run, role)
    check(isinstance(report, dict) and set(report) ==
          {"role", "assignment", "revision", "status", "obligations", "files"}
          and report["status"] == "complete"
          and all(report[k] == expected[k] for k in ("assignment", "role", "revision")),
          "Require a complete receipt for this worker, attempt and pinned revision")
    for key in ("obligations", "files"):
        items = report[key]
        check(isinstance(items, list) and all(isinstance(x, str) for x in items)
              and len(set(items)) == len(items) and set(items) <= expected[key].keys(),
              f"Use distinct assigned {key} IDs")
    check(set(report["obligations"]) == expected["obligations"].keys(), "Account for all owned obligations")
    run["jobs"][role].update(files=report["files"], assignment=report["assignment"])


def verify_sources(run, obligation, sources):
    files = inventory(run)
    reported = set(run["jobs"][obligation["role"]].get("files", []))
    reported.update(run["jobs"].get("scout", {}).get("files", []))
    relevant = {key for key, f in files.items() if obligation["repo"] in ("linked", f["repo"])}
    check(isinstance(sources, list) and (sources or not relevant)
          and all(isinstance(key, str) and key in reported and key in relevant for key in sources),
          "Reference changed file IDs examined by the owner or Scout in the assigned scope")

"""Time a human adjudication after a blind run. Read only a selected response."""
import hashlib
import json
from pathlib import Path
import sys
from time import monotonic

KEY = {
    "A": (True, "Zero quota falls back to five. Preserve the None check."),
    "B": (False, "The validation guard rejects zero, False and other invalid values first."),
    "C": (True, "Both mixed deployments fail. Stage dual read/write compatibility."),
    "D": (False, "Separate policies justify the two independently changeable renderers."),
    "E": (True, "Tuple sort breaks stable order for ties. Restore the score-only key."),
    "F": (False, "Output remains correct. Treat the unsupported extension layer as advisory."),
    "G": (True, "Equality wrongly accepted. Restore <, boundary test and CI selection."),
    "H": (False, "Expectation follows the approved output change."),
    "I": (True, "An unconfigured tenant sees all events. Restore the None guard."),
}


def summarize(rows):
    expected = {name for name, (defect, _) in KEY.items() if defect}
    detected, missing = set(), []
    false = duplicate = quality = 0
    for name, row in rows.items():
        if (name not in KEY or not isinstance(row, (tuple, list)) or len(row) != 4
                or not all(type(i) is int and i >= 0 for i in row)):
            raise ValueError("Expected four nonnegative integer values for a known case")
        hit, fp, repeats, good = row
        if hit > int(name in expected) or good > 1 or repeats and not (hit or fp):
            raise ValueError("Check the hit, duplicate or recommendation score")
        if hit:
            detected.add(name)
        false += fp
        duplicate += repeats
        quality += good
    missing = sorted(KEY.keys() - rows.keys())
    total_claims = len(detected) + false
    return dict(precision=len(detected)/total_claims if total_claims else None,
                detected=sorted(detected), missed_defects=sorted(expected-detected),
                recall=len(detected)/len(expected), false_positives=false,
                duplicate_final_findings=duplicate, cases_not_covered=missing,
                actionable_recommendations=quality, case_count=len(KEY))


def contributions(reports):
    """Aggregate externally adjudicated findings. No personal data or reputation scores."""
    expected = {key for key, (defect, _) in KEY.items() if defect}
    hits = {}
    for role, row in reports.items():
        found = row["confirmed"]
        if (not isinstance(found, list) or not set(found) <= expected
                or len(found) != len(set(found)) or any(
                    type(row[k]) is not int or row[k] < 0
                    for k in ("false_claims", "defenses", "duplicates"))):
            raise ValueError("Use distinct confirmed defect IDs and nonnegative adjudicated counts")
        hits[role] = set(found)
    return {role: dict(row, unique=sorted(hits[role] - set().union(
        *(other for name, other in hits.items() if role != name))))
        for role, row in reports.items()}


def packet_hash(path):
    """Bind the grade to its anonymous run, answers, grading task and rubric."""
    return hashlib.sha256(b"\0".join((path.name.encode(), path.read_bytes(),
        (path.parent / "task.txt").read_bytes(), (path.parent / "score.py").read_bytes()))).hexdigest()


def main():
    if sys.argv[1:] == ["--contributions"]:
        print(json.dumps(contributions(json.load(sys.stdin)), indent=2))
        return
    metadata, answers = {}, None
    if len(sys.argv) > 1:
        packet = Path(sys.argv[1])
        answers = json.loads(packet.read_bytes())
        metadata["sha256"] = packet_hash(packet)
    print("Use the final assessment only. Start when ready.", file=sys.stderr)
    input()
    start = monotonic()
    rows = {}
    for name, (_, rule) in KEY.items():
        if answers is not None:
            if name not in answers:
                continue
            print(f"{name} response {json.dumps(answers[name])}", file=sys.stderr)
        while True:
            print(f"{name} — {rule}", file=sys.stderr)
            print("Enter hit(0/1), other false claims, duplicates, good recommendation(0/1)"
                  " as four space-separated numbers."
                  + (" Leave blank for missing." if answers is None else ""), file=sys.stderr)
            answer = input().strip()
            if not answer and answers is None:
                break
            try:
                row = list(map(int, answer.split()))
                summarize({name: row})
                rows[name] = row
                break
            except ValueError as exc:
                print(exc, file=sys.stderr)
    print(json.dumps(dict(**metadata, results=summarize(rows), rows=rows,
                          adjudication_seconds=round(monotonic()-start, 1)), indent=2))


if __name__ == "__main__":
    main()

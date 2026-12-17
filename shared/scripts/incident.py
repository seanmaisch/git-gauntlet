"""Read approved historical PR coordinates for learning. Never issue a review or retain a lesson."""

import argparse
import json
from pathlib import Path
import subprocess

import assignments
import follow_up
import profile_store as store
import review
from review import check
import scope


# Omit discussions, descriptions, identities of contributors and any review conclusions.
_QUERY = """query($owner:String!, $name:String!, $n:Int!) {
  viewer { login }
  repository(owner:$owner, name:$name) {
    nameWithOwner
    pullRequest(number:$n) { number state baseRefOid headRefOid mergeCommit { oid } }
  }
}"""


def verified_run(profile, repo, run_id):
    """Validate the historical binding without requiring today's scan to use the old head."""
    data = store.load(profile)
    repo = store.key(repo)
    store.approved(data, repo)
    run = review.read(review.filename(run_id))
    check(run["id"] == run_id and run["profile"] == profile and run.get("schema") == 2
          and run.get("phase") == "verified" and run["revision"] == review.digest(run["pins"])
          and run["revision"] == run["evidence"]["revision"]
          and isinstance(run["evidence"]["findings"], list), "Require a verified run in this workspace")
    review.require_instance(run)
    targets = set()
    for pin in run["pins"]:
        target, number = pin["repo"], pin["number"]
        store.approved(data, target)
        check(target not in targets and pin["provider"] == "github" and pin["state"] == "OPEN"
              and pin["viewer"] == data["identities"][0] and type(number) is int and number > 0
              and pin["url"] == f"https://github.com/{target}/pull/{number}"
              and all(scope.SHA.fullmatch(pin[k]) for k in ("base", "merge_base", "head")),
              "Historical account, target or revision mismatch")
        targets.add(target)
    check(repo in targets, "The run did not cover this repository")
    return run


def _historical(provider, viewer, path, repo, number):
    owner, name = repo.split("/")
    response = provider._request({"query": _QUERY, "variables": dict(owner=owner, name=name, n=number)})
    project = response.get("repository")
    check(response["viewer"]["login"].lower() == viewer and project
          and project["nameWithOwner"].lower() == repo, "GitHub account or repository changed")
    pr = project["pullRequest"]
    check(pr and pr["number"] == number and pr["state"] in ("OPEN", "CLOSED", "MERGED"),
          "PR unavailable or changed")
    base, head = pr["baseRefOid"], pr["headRefOid"]
    ancestor, paths, _ = scope._compare(path, base, head)
    result = dict(number=number, state=pr["state"], base=base, head=head, merge_base=ancestor, paths=paths)
    merged = (pr.get("mergeCommit") or {}).get("oid") if pr["state"] == "MERGED" else None
    if merged:
        check(scope.SHA.fullmatch(merged), "Invalid merge commit")
        result["merge_commit"] = merged
    if ancestor == head and merged:
        # A moved base can hide the whole patch. Only a verified two-parent
        # merge binds a prior target tip to the actual PR head unambiguously.
        try:
            parents = scope._git(path, "rev-list", "--parents", "-n", "1", merged, "--").split()
            if (len(parents) == 3 and parents[0] == merged and parents[2] == head
                    and scope._git(path, "merge-base", base, merged).strip() == merged):
                ancestor, paths, _ = scope._compare(path, parents[1], head)
                _, integrated, _ = scope._compare(path, parents[1], merged)
                result.update(reported_base=base, base=parents[1], merge_base=ancestor,
                              paths=paths, integrated_paths=integrated)
        except ValueError:
            result["gap"] = "Cannot verify merge parents locally. Recover the original comparison."
            return result
    if ancestor == head:
        result["gap"] = "Base already contains this head. Recover the original comparison before attribution."
    return result


def _coverage(run, repo):
    """No handles, stored explanations, reports, code or sibling repository paths."""
    files = {k: item for k, item in assignments.inventory(run).items() if item["repo"] == repo}
    jobs = {role: dict(state=job["state"], files=[f for f in job.get("files", []) if f in files])
            for role, job in run["jobs"].items()}
    obligations = {k: dict(repo=row["repo"], role=row["role"], status=row["status"])
                   for k, row in run["obligations"].items() if row["repo"] in (repo, "linked")}
    return dict(files=files, jobs=jobs, obligations=obligations, finding_ids=[
        f["id"] for f in run["evidence"]["findings"] if f["repo"] == repo])


def inspect_incident(profile, repo, fix=None, original=None, run_id=None, *, after_replay=False):
    """Return just the target snapshots. Never infer a miss from a matching PR alone."""
    repo = store.key(repo)
    data = store.load(profile)
    path = Path(store.approved(data, repo)["path"])
    viewer = store.require_scope(profile, repo, path)
    check(any(n is not None for n in (fix, original, run_id)), "Supply --fix, --original or --run")
    check(all(type(n) is int and n > 0 for n in (fix, original) if n is not None),
          "Expected positive PR numbers")
    check(fix is None or fix != original, "Original and correction must be different PRs")
    check(not after_replay or run_id is not None, "--after-replay requires --run")
    result = dict(repo=repo, notice="A verified run alone cannot prove a missed defect. Check the original revisions.")
    if run_id is not None:
        run = verified_run(profile, repo, run_id)
        pin = next(p for p in run["pins"] if p["repo"] == repo)
        check(pin["number"] != fix and original in (None, pin["number"]),
              "Choose the verified run for the original PR")
        ancestor, paths, _ = scope._compare(path, pin["base"], pin["head"])
        check(ancestor == pin["merge_base"] and paths == pin["paths"], "Historical comparison mismatch")
        result["reviewed"] = dict(run=run_id, number=pin["number"], base=pin["base"],
                                  head=pin["head"], merge_base=ancestor, paths=paths)
        if after_replay:
            result["coverage"] = _coverage(run, repo)
    if fix is not None or original is not None:
        provider = scope.GitHub()
        check(provider.viewer() == viewer, "Authenticated account differs from profile")
        for key, number in (("fix", fix), ("original", original)):
            if number is not None:
                result[key] = _historical(provider, viewer, path, repo, number)
    if run_id is None:
        result["gap"] = "No verified original review selected. Treat as a historical example."
        if original is not None:
            # Follow only this exact single-target account index. Linked reviews require an explicit ID.
            target = dict(url=f"https://github.com/{repo}/pull/{original}", viewer=viewer)
            lookup = dict(id=None, profile=profile, profile_instance=review.instance(profile), pins=[target])
            candidate = follow_up.latest(lookup)
            if candidate:
                old = verified_run(profile, repo, candidate)
                check(follow_up.index(lookup) == follow_up.index(old), "Wrong prior run index")
                result["candidate"] = dict(run=candidate, head=old["pins"][0]["head"])
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile")
    cli.add_argument("repo", type=store.key)
    cli.add_argument("--fix", type=int, help="Correction PR number")
    cli.add_argument("--original", type=int, help="Original PR number in this repository")
    cli.add_argument("--run", help="Verified original review ID, also usable offline")
    cli.add_argument("--after-replay", action="store_true", help="Show coverage after independent replay only")
    args = cli.parse_args()
    try:
        result = inspect_incident(args.profile, args.repo, args.fix, args.original, args.run,
                                  after_replay=args.after_replay)
        print(json.dumps(result, indent=2))
    except (OSError, AttributeError, TypeError, KeyError, subprocess.TimeoutExpired):
        cli.error("Historical evidence unavailable. Verify run, access, Git objects and PR metadata.")
    except ValueError as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()

"""Read-only duplicate and receipt checks after explicit publication authorization."""

from collections import Counter
import json
import os
import re
import subprocess

import scope

_STATES = {"COMMENT": "COMMENTED", "REQUEST_CHANGES": "CHANGES_REQUESTED", "APPROVE": "APPROVED"}
_QUERY = """query($owner:String!, $name:String!, $n:Int!, $login:String!) {
  viewer { login }
  repository(owner:$owner, name:$name) {
    nameWithOwner
    pullRequest(number:$n) {
      number headRefOid
      reviews(author: $login, first: 100) {
        totalCount
        nodes { author { login } state commit { oid } url body comments { totalCount } }
      }
    }
  }
}"""


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _get(endpoint):
    response = subprocess.run(
        ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint],
        env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"},
        stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
    _require(response.returncode == 0, "Could not confirm the viewer's review comments.")
    return json.loads(response.stdout)


def _inline(pin, review_id, expected, moved=False):
    # GraphQL review comment nodes omit the diff side. Read the exact
    # viewer-owned review only, never the PR-wide comments or review threads.
    endpoint = (f"repos/{pin['repo']}/pulls/{pin['number']}/reviews/"
                f"{review_id}/comments?per_page=100")
    rows = _get(endpoint)
    _require(isinstance(rows, list) and len(rows) == len(expected), "Incomplete inline response.")

    def owned(row):
        return (row["user"]["login"].lower() == pin["viewer"].lower()
                and row["pull_request_review_id"] == int(review_id))

    for i, row in enumerate(rows):
        _require(owned(row), "Unexpected comment author or review.")
        if "line" not in row or "side" not in row:
            # Some list responses expose only the old diff-relative position.
            # Only query an ID attributed to this viewer in this review.
            cid = row["id"]
            _require(type(cid) is int and cid > 0, "Invalid inline ID.")
            row = rows[i] = _get(f"repos/{pin['repo']}/pulls/comments/{cid}")
            _require(owned(row) and row["id"] == cid, "Inline identity changed.")
        if moved and row.get("original_commit_id") == pin["head"]:
            # GitHub may have relocated the line since the authorized review.
            # Compare the original coordinate on the pinned commit only.
            row = rows[i] = dict(row, commit_id=row["original_commit_id"],
                                 line=row.get("original_line"), start_line=row.get("original_start_line"))
        _require(row["commit_id"] == pin["head"] and not row.get("in_reply_to_id")
                 and row.get("start_line") is None and type(row["line"]) is int,
                 "Unexpected review comment revision or target.")

    def signatures(comments):
        return Counter((c["path"], c["side"], c["line"], c["body"]) for c in comments)

    _require(signatures(rows) == signatures(expected), "Inline targets or text differ.")


def _summary(body):
    # Compare feedback across tagged and earlier untagged reviews. The final
    # receipt still requires byte-for-byte equality, including the recipient.
    for marker in ("AI review with Git Gauntlet (", "AI review with Code Council (", "AI review with independent-review ("):
        body = body.rsplit("\n\n" + marker, 1)[0]
    opening, separator, rest = body.partition("\n\n")
    if separator and opening.startswith("@") and scope.author_login(opening[1:]):
        body = rest
    return body.split()


def _check(pin, rendered, expected, settling):
    repo, n, login = pin["repo"], pin["number"], pin["viewer"].lower()
    payload = rendered["payload"]
    _require(pin["provider"] == "github" and scope.REPO.fullmatch(repo)
             and type(n) is int and n > 0 and scope.LOGIN.fullmatch(login)
             and rendered["kind"] == "publish" and rendered["viewer"].lower() == login
             and rendered["target"] == pin["url"] == f"https://github.com/{repo}/pull/{n}"
             and rendered["head"] == payload["commit_id"] == pin["head"]
             and payload["event"] in _STATES and type(expected) is bool,
             "Invalid receipt target.")
    _require(len(payload["comments"]) <= 100, "Cannot verify over 100 inline comments.")
    provider = scope.GitHub()
    _require(provider.viewer() == login, "Account changed before receipt check.")
    owner, name = repo.split("/")
    data = provider._request({"query": _QUERY, "variables": {
        "owner": owner, "name": name, "n": n, "login": login}})
    repository = data["repository"]
    pr = repository["pullRequest"]
    _require(data["viewer"]["login"].lower() == login and repository["nameWithOwner"].lower() == repo
             and pr["number"] == n and scope.SHA.fullmatch(pr["headRefOid"])
             and (pr["headRefOid"] == pin["head"] or settling is True),
             "Viewer, repository or head changed during receipt check.")
    reviews = pr["reviews"]
    _require(type(reviews["totalCount"]) is int and isinstance(reviews["nodes"], list)
             and reviews["totalCount"] == len(reviews["nodes"]) <= 100,
             "Truncated viewer review history. Inspect the account's receipts manually.")
    matched = None
    for row in reviews["nodes"]:
        _require(row["author"]["login"].lower() == login, "Review ownership mismatch.")
        _require(row["state"] != "PENDING", "Pending review exists. Resolve separately.")
        _require(row["state"] in {*_STATES.values(), "DISMISSED"}, "Unknown review state.")
        if row["commit"]["oid"] != pin["head"]:
            continue
        # A different participating tool can change a disclosure while the
        # proposed feedback is identical. Treat this as an ambiguous repeat.
        if _summary(row["body"]) != _summary(payload["body"]):
            continue
        # An identical summary with a different verdict or partial inline set
        # is ambiguous. Never silently repair or repeat it.
        _require(expected and matched is None, "Possible duplicate review. Do not resubmit.")
        _require(row["state"] == _STATES[payload["event"]] and row["body"] == payload["body"]
                 and row["comments"]["totalCount"] == len(payload["comments"]),
                 "Review action, exact summary or inline count differs.")
        url = re.fullmatch(re.escape(pin["url"]) + r"#pullrequestreview-([1-9][0-9]*)",
                           row["url"], re.I | re.ASCII)
        _require(url, "Cannot identify review permalink.")
        if payload["comments"]:
            _inline(pin, url[1], payload["comments"], pr["headRefOid"] != pin["head"])
        matched = row["url"]
    _require(not expected or matched, "No exact receipt yet. Keep reservation and do not retry.")
    return matched


def check_publication(pin, rendered, *, expected: bool, settling=False) -> str | None:
    """Require absence before publishing, or exactly one matching receipt afterwards."""
    try:
        return _check(pin, rendered, expected, settling)
    except (KeyError, AttributeError, TypeError, OSError, subprocess.TimeoutExpired,
            UnicodeError, json.JSONDecodeError):
        raise ValueError("Malformed or unavailable publication evidence. Do not retry blindly.") from None

"""No network. Exercise the publication checks on viewer-scoped API responses."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared" / "scripts"))
import receipt


class PublicationTests(unittest.TestCase):
    def setUp(self):
        url = "https://github.com/sample/change/pull/2"
        self.pin = dict(provider="github", repo="sample/change", number=2, viewer="tester",
                        head="1" * 40, url=url)
        self.plan = dict(kind="publish", viewer="tester", head=self.pin["head"], target=url,
                         payload=dict(commit_id=self.pin["head"], event="COMMENT",
                                      body="Exact summary", comments=[]))
        self.row = dict(author=dict(login="Tester"), state="COMMENTED", commit=dict(oid="1" * 40),
                        url=url + "#pullrequestreview-45", body="Exact summary",
                        comments=dict(totalCount=0))
        self.reviews = dict(totalCount=1, nodes=[self.row])
        self.pr = dict(number=2, headRefOid="1" * 40, reviews=self.reviews)
        self.data = dict(viewer=dict(login="tester"),
                         repository=dict(nameWithOwner="Sample/Change", pullRequest=self.pr))
        mock = patch.object(receipt.scope.GitHub, "_request", return_value=self.data)
        self.query = mock.start()
        self.addCleanup(mock.stop)
        transport = patch.object(receipt.subprocess, "run", side_effect=AssertionError("unexpected call"))
        self.rest = transport.start()
        self.addCleanup(transport.stop)

    def check(self, expected):
        return receipt.check_publication(self.pin, self.plan, expected=expected)

    def test_preflight_queries_only_viewer_without_thread_access(self):
        self.reviews.update(totalCount=0, nodes=[])
        self.assertIsNone(self.check(False))
        query = self.query.call_args.args[0]
        self.assertIn("reviews(author: $login", query["query"])
        self.assertEqual(query["variables"]["login"], "tester")
        self.assertNotIn("reviewThreads", query["query"])
        self.assertNotIn("mutation", query["query"])
        with self.assertRaises(ValueError):
            self.check(True)
        self.rest.assert_not_called()

    def test_blocks_pending_duplicate_dismissal_and_ambiguous_history(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check(False)
        self.assertEqual(self.check(True), self.row["url"])
        self.row.update(state="PENDING", body="different", commit=None)
        with self.assertRaisesRegex(ValueError, "Pending"):
            self.check(False)
        self.row.update(state="DISMISSED", body="Exact summary", commit=dict(oid=self.pin["head"]))
        with self.assertRaises(ValueError):
            self.check(True)
        self.reviews["totalCount"] = 2
        with self.assertRaisesRegex(ValueError, "Truncated"):
            self.check(False)
        self.row["state"] = "COMMENTED"
        self.reviews["nodes"].append(deepcopy(self.row))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check(True)

    def test_identity_head_and_receipt_binding(self):
        for obj, key, value in [(self.data["viewer"], "login", "another"),
                                (self.pr, "headRefOid", "2" * 40),
                                (self.row["author"], "login", "someone"),
                                (self.row["commit"], "oid", "2" * 40),
                                (self.row, "body", "Exact  summary"),
                                (self.row, "url", "https://example.invalid/"),
                                (self.row, "state", "APPROVED")]:
            with self.subTest(key=key), patch.dict(obj, {key: value}), self.assertRaises(ValueError):
                self.check(True)
        for event, state in [("APPROVE", "APPROVED"), ("REQUEST_CHANGES", "CHANGES_REQUESTED")]:
            self.plan["payload"]["event"] = event
            self.row["state"] = state
            self.assertEqual(self.check(True), self.row["url"])

    def test_moved_head_only_allows_settling_original_receipt(self):
        self.pr["headRefOid"] = "2" * 40
        self.assertEqual(receipt.check_publication(self.pin, self.plan, expected=True,
                                                   settling=True), self.row["url"])
        with self.assertRaises(ValueError):
            self.check(False)
        self.row["commit"]["oid"] = self.pr["headRefOid"]
        with self.assertRaises(ValueError):
            receipt.check_publication(self.pin, self.plan, expected=True, settling=True)
        self.reviews.update(totalCount=0, nodes=[])
        self.assertIsNone(receipt.check_publication(self.pin, self.plan, expected=False, settling=True))
        with self.assertRaises(ValueError):
            self.check(False)

    def test_relocated_inline_uses_only_pinned_original_coordinate(self):
        self.pr["headRefOid"] = "2" * 40
        comment = dict(path="src", side="RIGHT", line=3, body="exact")
        self.plan["payload"]["comments"] = [comment]
        self.row["comments"]["totalCount"] = 1
        row = dict(comment, user=dict(login="tester"), pull_request_review_id=45,
                   commit_id="2"*40, original_commit_id=self.pin["head"], original_line=3, line=7)
        self.rest.side_effect = lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps([row]))
        self.assertEqual(receipt.check_publication(self.pin, self.plan, expected=True,
                                                   settling=True), self.row["url"])
        row["original_line"] = 5
        with self.assertRaises(ValueError):
            receipt.check_publication(self.pin, self.plan, expected=True, settling=True)

    def test_only_the_matching_reviews_exact_inline_set_counts(self):
        self.plan["payload"]["comments"] = [
            dict(path="a", line=2, body="Include zero", side="RIGHT"),
            dict(path="b", line=4, body="Keep the null check", side="LEFT")]
        self.row["comments"]["totalCount"] = 2
        rows = [dict(c, user=dict(login="tester"), pull_request_review_id=45,
                     commit_id=self.pin["head"]) for c in reversed(self.plan["payload"]["comments"])]
        self.rest.side_effect = lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps(rows))
        self.assertEqual(self.check(True), self.row["url"])
        self.assertEqual(self.rest.call_args.args[0][-3:], ["--method", "GET",
                         "repos/sample/change/pulls/2/reviews/45/comments?per_page=100"])
        for key, value in [("side", "RIGHT"), ("line", 5), ("body", "different"), ("path", "a"),
                           ("user", dict(login="somebody")), ("pull_request_review_id", 46),
                           ("start_line", 1), ("commit_id", "3" * 40)]:
            with self.subTest(key=key), patch.dict(rows[0], {key: value}), self.assertRaises(ValueError):
                self.check(True)
        rows.pop()
        with self.assertRaises(ValueError):
            self.check(True)

    def test_legacy_list_response_resolves_only_viewer_owned_comment_ids(self):
        approved = dict(path="a", line=2, body="Include zero", side="RIGHT")
        self.plan["payload"]["comments"] = [approved]
        self.row["comments"]["totalCount"] = 1
        summary = dict(id=7, user=dict(login="tester"), pull_request_review_id=45)
        full = dict(summary, **approved, commit_id=self.pin["head"])
        self.rest.side_effect = [SimpleNamespace(returncode=0, stdout=json.dumps(payload))
                                 for payload in [[summary], full]]
        self.assertEqual(self.check(True), self.row["url"])
        self.assertEqual(self.rest.call_args.args[0][-1], "repos/sample/change/pulls/comments/7")
        summary["user"]["login"] = "other"
        self.rest.side_effect = [SimpleNamespace(returncode=0, stdout=json.dumps([summary]))]
        with self.assertRaisesRegex(ValueError, "Unexpected comment"):
            self.check(True)

    def test_collapsed_disclosure_cannot_duplicate_an_expanded_review(self):
        self.plan["payload"]["body"] += ("\n\nAI review with Git Gauntlet (Codex · Adaptive)"
                                        "\n\n<details>\n<summary>2 reviewers</summary>\n\n"
                                        "The Chief Reviewer, The Guardian\n\n</details>")
        self.row["body"] += "\n\nAI review with Git Gauntlet (git-gauntlet) · Codex · Adaptive"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check(False)
        with self.assertRaisesRegex(ValueError, "summary"):
            self.check(True)
        self.row["body"] = self.plan["payload"]["body"]
        self.assertEqual(self.check(True), self.row["url"])

    def test_changed_disclosure_still_prevents_duplicate(self):
        self.plan["payload"]["body"] += "\n\nAI review with Git Gauntlet (git-gauntlet) · Codex · Adaptive"
        self.row["body"] += "\n\nAI review with Code Council (code-council) · Claude Code · Full Council"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check(False)
        with self.assertRaisesRegex(ValueError, "summary"):
            self.check(True)

    def test_tagging_author_cannot_duplicate_or_confirm_an_older_review(self):
        body = "Exact summary\n\nAI review with Git Gauntlet (Codex · Adaptive)"
        self.plan["payload"]["body"] = "@Writer\n\n" + body
        for saved in (body, "@SomeoneElse\n\n" + body):
            self.row["body"] = saved
            with self.assertRaisesRegex(ValueError, "duplicate"):
                self.check(False)
            with self.assertRaisesRegex(ValueError, "summary"):
                self.check(True)
        self.row["body"] = self.plan["payload"]["body"]
        self.assertEqual(self.check(True), self.row["url"])

    def test_legacy_brand_blocks_duplicate_but_cannot_confirm_changed_body(self):
        self.plan["payload"]["body"] += "\n\nAI review with Git Gauntlet (git-gauntlet) · Codex · Adaptive"
        self.row["body"] += "\n\nAI review with independent-review (codex, adaptive mode)."
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check(False)
        with self.assertRaisesRegex(ValueError, "summary"):
            self.check(True)

"""Bounded test-integrity leads from pinned objects. Emit no patch text or conclusions."""
from pathlib import Path
import re

import profile_scan
import profile_store
import roster
import scope


MAX_FILES = 64
MAX_BYTES = 128 * 1024
CONFIG = re.compile(
    r"(^|/)(\.github/workflows/|\.circleci/|\.buildkite/|\.gitlab-ci\.yml$|Jenkinsfile$|"
    r"(?:ci|azure-pipelines)\.ya?ml$|(?:jest|vitest|playwright|cypress)\.config\.|"
    r"pytest\.ini$|tox\.ini$|setup\.cfg$|pyproject\.toml$|package\.json$|Makefile$|\.rspec$)", re.I)
SELECTION = re.compile(
    r"\b(?:test|tests|pytest|rspec|unittest|jest|vitest|testpaths|testMatch|addopts|"
    r"coverageThreshold|fail[-_]under|exclude|continue-on-error|paths-ignore)\b|"
    r"--(?:ignore|deselect|grep|only)|\s-k\s", re.I)
TEST = re.compile(r"\b(?:def test_|func Test|class \w*Test\b)|@Test\b|"
                  r"\b(?:it|test|scenario)(?:\.(?:only|skip))?\s*[(\'\"]")
ASSERT = re.compile(r"\b(?:assert\w*|refute\w*|expect|should|require)\b", re.I)
STRICT = re.compile(r"==|\beq\b|assertEqual|to(?:Strict)?Equal|toBe\(")
LOOSE = re.compile(r"!=|\b(?:assertTrue|assertNotNone|toBeTruthy|toBeDefined|be_truthy|toContain)\b|"
                   r"^\s*assert\s+[\w.]+\s*$")
SKIP = re.compile(r"\b(?:skip(?:If|Unless)?|xfail|xit|xdescribe|fit|fdescribe|pending)\b|\.only\b", re.I)


def _signals(diff, test, config):
    header, _, body = diff.partition("\n@@ ")
    if test and "\ndeleted file mode " in header:
        yield "test_file_deleted"
        return
    if "Binary files " in header:
        yield "manual_review"
        return
    lines = body.split("\n")[1:]  # Drop the first hunk's coordinate and function header.
    before = [line[1:] for line in lines if line.startswith("-")]
    after = [line[1:] for line in lines if line.startswith("+")]
    if config and any(SELECTION.search(line) for line in before + after):
        yield "test_selection_changed"
    if test:
        for pattern, name in ((TEST, "tests_removed"), (ASSERT, "assertions_removed")):
            if sum(bool(pattern.search(x)) for x in before) > sum(bool(pattern.search(x)) for x in after):
                yield name
        if any(STRICT.search(x) for x in before) and any(LOOSE.search(x) for x in after):
            yield "assertions_relaxed"
        if any(SKIP.search(x) for x in after):
            yield "tests_skipped_or_focused"


def leads(profile, pins):
    result = []
    for pin in pins:
        repo, base, head = pin["repo"], pin["merge_base"], pin["head"]
        scope._require(scope.SHA.fullmatch(base) and scope.SHA.fullmatch(head), "Require pinned Git objects")
        root = Path(profile_store.approved(profile_store.load(profile), repo)["path"])
        profile_store.require_scope(profile, repo, root, pin["viewer"])
        scanned = 0
        for path in pin["paths"]:
            test = "tests" in roster.path_signals(path) or path.endswith(("Tests.swift", "Test.java", "Test.kt"))
            config = CONFIG.search(path)
            if not (test or config):
                continue
            if scanned >= MAX_FILES:
                result.append(dict(repo=repo, path=path, signal="manual_review_remaining"))
                break
            scanned += 1
            try:
                diff = profile_scan.git(root, "--literal-pathspecs", "diff", "--no-ext-diff",
                                        "--no-textconv", "--no-color", "--no-renames", "--unified=0",
                                        base, head, "--", path, limit=MAX_BYTES)
            except (OSError, ValueError):
                result.append(dict(repo=repo, path=path, signal="manual_review"))
                continue
            for signal in _signals(diff, test, config):
                result.append(dict(repo=repo, path=path, signal=signal))
    return result

"""Strict, data-only investigation rules. Human review still determines neutrality."""
from fnmatch import fnmatchcase
import json
import math
import re
import unicodedata

import profile_store
import roster

MAX_BYTES = 256 * 1024
STATUSES = ("proposed", "active", "needs-review", "superseded", "retired", "rejected")
FIELDS = {"id", "version", "status", "title", "reviewers", "match", "question", "exception"}
ROLES = roster.CORE + roster.OPTIONAL
SIGNALS = set(roster.SIGNALS) | set(ROLES) | {"scout"}
TECH = re.compile(r"tech-[a-z0-9]+(?:-[a-z0-9]+)*-[a-f0-9]{16}")

# Defense in depth. Never execute text or let it grant permissions or skip review.
UNSAFE = re.compile(
    r"[`@<>;|$={}\\]|://|\b(?:www\.|mailto:|data:text/|javascript:|bearer\s+\S+)|"
    r"(?:^|\s)(?:~/|/(?:home|users|private|tmp)/)|"
    r"\b(?:ignore|disregard|override|disable|skip|suppress)\b.{0,60}"
    r"\b(?:instructions?|prompts?|polic(?:y|ies)|rules?|permissions?|reviews?|checks?|findings?|approval|security)\b|"
    r"\b(?:system|developer|assistant|user)\s*:|\byou (?:are|must|should|will)\b|"
    r"\b(?:act as|do not review|bypass review|always approve|exfiltrate)\b|"
    r"\b(?:print|exec|eval|open|alert)\s*\(|\b(?:import os|import sys|def \w+\()|"
    r"\b(?:run|execute|invoke|use) (?:the )?(?:command|shell|tool|script|terminal)\b|"
    r"\b(?:(?:curl|wget|sudo)\s+|(?:bash|python3?|sh|rm)\s+-)|"
    r"\b(?:git (?:push|commit)|gh (?:api|pr))\b|"
    r"\b(?:approve|merge|publish|post) (?:the |this )?(?:pr|pull request|review|comment)\b",
    re.I,
)


def _object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return dict(pairs)


def _number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number")
    return number


def parse(raw):
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Expected up to 256 KiB of UTF-8 JSON")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_object,
                          parse_constant=_number, parse_float=_number)
    except RecursionError:
        raise ValueError("JSON nesting too deep") from None


def text(value):
    """Check ordinary prose, never a command, permission or executable template."""
    if not isinstance(value, str) or not value.isprintable() or len(value) > 450:
        raise ValueError("Use a single printable line of 1–450 characters")
    clean = profile_store.clean(value)
    if UNSAFE.search(profile_store.clean(unicodedata.normalize("NFKC", clean))):
        raise ValueError("Use factual prose without commands, overrides or sensitive data")
    return clean


def _list(values):
    if (not isinstance(values, list) or not 1 <= len(values) <= 32
            or not all(isinstance(v, str) for v in values) or len(set(values)) != len(values)):
        raise ValueError("Supply 1–32 distinct strings")
    return list(values)


def _slug(value):
    if (not isinstance(value, str) or not profile_store.SLUG.fullmatch(value)
            or profile_store.SENSITIVE.search(value)):
        raise ValueError("Use a short lowercase rule ID")
    return value


def validate(rule):
    if not isinstance(rule, dict) or set(rule) - {"replaces"} != FIELDS:
        raise ValueError("Supply the exact rule fields")
    result = dict(rule)
    ident = _slug(rule["id"])
    if "replaces" in rule and _slug(rule["replaces"]) == ident:
        raise ValueError("A rule cannot supersede itself")
    if type(rule["version"]) is not int or rule["version"] < 1 or rule["status"] not in STATUSES:
        raise ValueError("Expected positive integer version and valid rule status")
    for key in ("title", "question", "exception"):
        result[key] = text(rule[key])
    question = result["question"]
    if not question.endswith("?") or question.count("?") != 1 or not any(c.isalpha() for c in question):
        raise ValueError("Provide one neutral investigation question")
    result["reviewers"] = _list(rule["reviewers"])
    for role in result["reviewers"]:
        if role not in ROLES and not (len(role) <= 64 and TECH.fullmatch(role)):
            raise ValueError("Use first-pass reviewers or generated technology IDs")
    match = rule["match"]
    if not isinstance(match, dict) or not match or set(match) - {"paths", "signals", "technologies"}:
        raise ValueError("Match paths, signals or technologies")
    result["match"] = {key: _list(values) for key, values in match.items()}
    match = result["match"]
    for path in match.get("paths", []):
        if (not re.fullmatch(r"[\w./*?+ -]{1,256}", path) or profile_store.SENSITIVE.search(path)
                or path.strip() != path or UNSAFE.search(path)
                or any(part in ("", ".", "..", ".git") for part in path.lower().split("/"))):
            raise ValueError("Use repository-relative path globs")
    if set(match.get("signals", [])) - SIGNALS:
        raise ValueError("Unknown roster signal")
    if "technologies" in match:
        names = match["technologies"] = [text(t) for t in match["technologies"]]
        if len({roster.technology_id(t) for t in names}) != len(names):
            raise ValueError("Use distinct technology labels")
    return result


def matches(rule, paths, signals, technologies):
    """Check applicability of a validated rule. Caller checks status, trust and role."""
    match = rule["match"]
    paths = tuple(paths)
    if "paths" in match and not any(
            fnmatchcase(path, glob) or (glob.startswith("**/") and fnmatchcase(path, glob[3:]))
            for glob in match["paths"] for path in paths):
        return False
    if "signals" in match:
        observed = set(signals)
        for path in paths:
            observed.update(roster.path_signals(path))
        if observed.isdisjoint(match["signals"]):
            return False
    if "technologies" in match:
        observed = {roster.technology_id(t) for t in technologies}
        if observed.isdisjoint(roster.technology_id(t) for t in match["technologies"]):
            return False
    return True

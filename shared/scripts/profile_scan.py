"""Metadata-only discovery. Never check out, install or import the target code."""

import collections
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import threading

try:
    import tomllib
except ImportError:  # Python 3.10
    tomllib = None


SHA = re.compile(r"[a-f0-9]{40}(?:[a-f0-9]{24})?")
HANDLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}")
SENSITIVE = re.compile(
    r"https?://|[\w.+-]+@[\w.-]+\.\w+|"
    r"(?:password|secret|token|api[_-]?key)\s*[:=]|"
    r"gh[pousr]_|github_pat_|BEGIN [\w ]*PRIVATE KEY", re.I,
)
LANG = {
    "c": "C", "cpp": "C++", "hpp": "C++", "cc": "C++", "cs": "C#",
    "css": "CSS", "html": "HTML", "js": "JavaScript", "mjs": "JavaScript",
    "cjs": "JavaScript", "jsx": "JavaScript", "ts": "TypeScript",
    "tsx": "TypeScript", "py": "Python", "rb": "Ruby", "php": "PHP",
    "go": "Go", "rs": "Rust", "scala": "Scala", "swift": "Swift",
    "java": "Java", "kt": "Kotlin", "ex": "Elixir", "exs": "Elixir",
    "sh": "Shell", "sql": "SQL", "r": "R", "dart": "Dart", "tf": "HCL",
    "vue": "Vue", "svelte": "Svelte", "lua": "Lua", "clj": "Clojure",
}
MARKERS = {
    "Dockerfile", "Jenkinsfile", "Makefile", "Rakefile", "Gemfile",
    "go.sum", "Cargo.lock", "requirements.txt", "Pipfile", "poetry.lock",
    "uv.lock", "pom.xml", "build.gradle", "build.gradle.kts", "Package.swift",
    "Package.resolved", "pnpm-lock.yaml", "package-lock.json", "yarn.lock",
    "compose.yaml", "docker-compose.yml", "composer.lock", "mix.exs",
}
PARSERS = {"package.json", "composer.json", "requirements.txt", "go.mod",
           "Gemfile.lock", "Cargo.toml", "pyproject.toml"}
SKIP = {"node_modules", "vendor", ".venv", "dist", "build", "target"}
HISTORY = re.compile(r"\b(revert(?:ed|s)?|regress(?:ion|ed)?|rollback|hotfix)\b", re.I)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def since(years):
    today = dt.datetime.now(dt.timezone.utc).date()
    try:
        return today.replace(year=today.year - years).isoformat()
    except ValueError:  # Leap day
        return today.replace(year=today.year - years, day=28).isoformat()


def fingerprint(profile, address):
    return hashlib.sha256((profile["salt"] + address.strip().lower()).encode()).hexdigest()


def matches(profile, address):
    if fingerprint(profile, address) in profile["aliases"]:
        return True
    match = re.fullmatch(r"(?:\d+\+)?([\w-]+)@users\.noreply\.github\.com",
                         address.strip().lower())
    return bool(match and match[1] in profile["identities"])


def coauthor(profile, text):
    return any(matches(profile, value) for value in re.findall(r"<([^<>\s]+@[^<>\s]+)>", text))


@contextlib.contextmanager
def git_output(path, *args):
    # Strip inherited GIT_DIR, object overrides and credential variables. Local
    # Git configuration is trusted only for a user-approved local checkout.
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT") if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="", LC_ALL="C")
    cmd = ["git", "--no-pager", "-C", str(path), "-c", "core.hooksPath=/dev/null",
           "-c", "core.fsmonitor=false", "-c", "log.showSignature=false", *args]
    with subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        timeout = threading.Timer(240, process.kill)
        timeout.start()
        try:
            yield process.stdout
            if process.wait():
                raise ValueError(f"Git {args[0]} failed, check path, objects, timeout and Git version")
        finally:
            timeout.cancel()
            if process.poll() is None:
                process.kill()


def git(path, *args, limit=128 << 20):
    with git_output(path, *args) as output:
        raw = output.read(limit + 1)
        if len(raw) > limit:
            raise ValueError(f"metadata exceeds {limit} bytes")
    return raw.decode("utf-8", "replace")


def fields_from(stream):
    # Stream history so a large checkout does not retain contributors' emails,
    # subjects and changed paths in memory for the duration of the scan.
    tail = b""
    while chunk := stream.read(1 << 16):
        fields = (tail + chunk).split(b"\0")
        tail = fields.pop()
        if len(tail) > 2 << 20:
            raise ValueError("unusually large Git metadata field, inspect manually")
        for field in fields:
            yield field.decode("utf-8", "replace")
    if tail:
        raise ValueError("truncated Git metadata")


def checkout(path):
    root = Path(path).expanduser().resolve(strict=True)
    if Path(git(root, "rev-parse", "--show-toplevel").strip()).resolve() != root:
        raise ValueError("supply the checkout root")
    return str(root)


def pinned(path, rev):
    if not SHA.fullmatch(rev) or git(path, "cat-file", "-t", rev).strip() != "commit":
        raise ValueError("use the full, lowercase SHA of an available commit")
    return rev


def language(path):
    file = PurePosixPath(path)
    if SKIP.intersection(file.parts):
        return None
    return LANG.get(file.suffix[1:].lower())


def history(profile, path, rev, include_files=True):
    start = since(profile["years"])
    args = ["log", "--no-renames", "-z", "--no-notes", "--no-show-signature",
            "--since-as-filter=" + start + "T00:00:00Z",
            "--format=%x00%H%x00%aI%x00%ae%x00%(trailers:key=Co-authored-by,valueonly)%x00"
            + ("%s" if include_files else "")]
    if include_files:
        args.append("--name-only")
    with git_output(path, *args, rev, "--") as stream:
        result = summarize_history(profile, fields_from(stream), start, include_files)
    result["shallow"] = git(path, "rev-parse", "--is-shallow-repository").strip() == "true"
    return result


def summarize_history(profile, fields, start, include_files):
    personal, signals, touched = {}, collections.Counter(), {}
    samples = []
    # Git paths cannot contain NUL. A blank field alone is valid in a header,
    # so consume all five fixed fields before looking for the next separator.
    next(fields, None)  # initial empty marker
    while True:
        sha = next(fields, None)
        if sha is None:
            break
        if not SHA.fullmatch(sha):
            raise ValueError("invalid Git record")
        try:
            date, email, trailers, subject = [next(fields) for _ in range(4)]
        except StopIteration:
            raise ValueError("truncated Git header") from None
        role = ("author" if matches(profile, email) else
                "coauthor" if coauthor(profile, trailers) else None)
        languages = set()
        if include_files:
            for name in fields:
                if not name:
                    break
                if role:
                    languages.add(language(name))
        elif next(fields, None):
            raise ValueError("invalid Git separator")
        if date[:10] < start:
            continue
        signal = HISTORY.search(subject)
        if signal:
            signals[signal[0].lower()] += 1
            if len(samples) < 24:
                samples.append(sha)
        if role:
            evidence = {"sha": sha, "date": date, "role": role}
            if role not in personal or personal[role]["date"] < date:
                personal[role] = evidence
            for lang in languages:
                if lang and (lang not in touched or touched[lang]["date"] < date):
                    touched[lang] = evidence
    return {"since": start, "contributions": personal, "touched_languages": touched,
            "history_signals": dict(signals), "inspect_commits": samples}


def dependencies(filename, text):
    if filename in {"package.json", "composer.json"}:
        data = json.loads(text)
        for section in ("dependencies", "devDependencies", "peerDependencies",
                        "optionalDependencies", "engines", "require", "require-dev"):
            yield from data.get(section, {}).items()
    elif filename in {"pyproject.toml", "Cargo.toml"}:
        if tomllib is None:
            raise ValueError("requires Python 3.11 to parse TOML")
        data = tomllib.loads(text)
        if filename == "Cargo.toml":
            for section in ("dependencies", "dev-dependencies", "build-dependencies"):
                for name, meta in data.get(section, {}).items():
                    yield name, meta.get("version") if isinstance(meta, dict) else meta
        else:
            project = data.get("project", {})
            if "requires-python" in project:
                yield "python", project["requires-python"]
            yield from data.get("tool", {}).get("poetry", {}).get("dependencies", {}).items()
            for spec in project.get("dependencies", []):
                yield from dependencies("requirements.txt", spec)
    elif filename == "go.mod":
        for line in text.splitlines():
            match = re.fullmatch(r"(?:require\s+)?([^\s]+)\s+(v[\d.]+[^\s]*)", line.strip())
            if match:
                yield match.groups()
    elif filename == "Gemfile.lock":
        yield from re.findall(r"^    ([\w.-]+) \(([\w.-]+)\)$", text, re.M)
    else:
        for line in text.splitlines():
            if len(line) > 256:
                continue
            match = re.fullmatch(r"([\w.-]+)(?:\[[\w., -]+\])?\s*([~=!<>\d.,* ]*)",
                                 line.split("#", 1)[0].split(";", 1)[0].strip())
            if match:
                yield match.groups()


def inventory(path, rev):
    tree = git(path, "ls-tree", "-r", "-z", "--full-tree", rev)
    languages, deps, markers, unknown = {}, {}, {}, collections.Counter()
    gaps = []
    count = withheld = 0
    for entry in tree.split("\0"):
        if not entry:
            continue
        meta, name = entry.split("\t", 1)
        if SENSITIVE.search(name) or len(name) > 450 or any(ord(c) < 32 for c in name):
            withheld += 1
            continue
        mode, kind, oid = meta.split()
        file = PurePosixPath(name)
        if kind != "blob" or mode == "120000":
            continue
        if SKIP.intersection(file.parts):
            continue
        lang = language(name)
        if lang:
            stat = languages.setdefault(lang, {"example": name, "files": 0})
            stat["files"] += 1
        elif re.fullmatch(r"\.[a-zA-Z0-9]{1,12}", file.suffix):
            unknown[file.suffix.lower()] += 1
        workflow = name.startswith(".github/workflows/")
        if file.name not in PARSERS and file.name not in MARKERS and not workflow:
            continue
        markers[name] = oid
        if file.name not in PARSERS:
            continue
        count += 1
        if count > 200:
            if count == 201:
                gaps.append("manifest parser capped at 200 files")
            continue
        try:
            body = git(path, "cat-file", "blob", oid, limit=2 << 20)
            packages = {}
            for package, version in dependencies(file.name, body):
                if not isinstance(package, str) or len(package) > 214:
                    continue
                if SENSITIVE.search(package):
                    withheld += 1
                    continue
                if not re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]+(?:/[\w.-]+)*", package):
                    continue
                # Persist only package identifiers and constrained version
                # syntax. Never keep registry URLs, local paths or options.
                safe = isinstance(version, str) and re.fullmatch(
                    r"[vV~^<>=!*|, .0-9xX+-]{1,80}", version)
                packages[package] = version if safe else "inspect"
            deps[name] = packages
        except (ValueError, TypeError, AttributeError, RecursionError):
            gaps.append("inspect " + name)
    if withheld:
        gaps.append(f"{withheld} unsafe identifiers omitted")
    return {"languages": languages, "markers": markers, "packages": deps,
            "other_extensions": dict(unknown), "parser_gaps": gaps}


def github(endpoint, **params):
    cmd = ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint]
    for key, value in params.items():
        cmd.extend(["-f", f"{key}={value}"])
    return _read_github(cmd)


def _read_github(cmd):
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=60,
                            env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"})
    if result.returncode:
        raise ValueError("GitHub read failed, check sign-in, scope and rate limits")
    return json.loads(result.stdout)


def suggestions(profile, owner):
    if owner not in profile["orgs"]:
        raise ValueError("owner outside approved suggestion scope")
    date = since(profile["years"])
    queries = []
    for login in profile["identities"]:
        queries.extend([
            ("issues", f"is:pr author:{login} created:>={date}", "PR author"),
            ("commits", f"author:{login} author-date:>={date}", "commit author"),
        ])
    queries.append(("commits", f'"Co-authored-by" author-date:>={date}', "trailer match"))
    repos, gaps = {}, []
    for endpoint, query, kind in queries:
        for page in range(1, 11):
            try:
                result = github("search/" + endpoint, q=f"org:{owner} " + query,
                                per_page=100, page=page)
            except (ValueError, subprocess.TimeoutExpired):
                gaps.append(f"{kind} stopped at page {page}, check access or quota")
                break
            if result.get("incomplete_results") or result["total_count"] > 1000:
                gaps.append(f"{kind} incomplete or capped")
            for item in result["items"]:
                if endpoint == "issues":
                    repo = item["repository_url"].split("/repos/")[-1]
                    ref = "#" + str(item["number"])
                else:
                    repo = item["repository"]["full_name"]
                    ref = item["sha"]
                    if kind == "trailer match":
                        message = item["commit"]["message"]
                        trailers = re.findall(r"(?im)^co-authored-by:\s*(.*)$", message)
                        if not coauthor(profile, "\n".join(trailers)):
                            continue
                if repo.lower().startswith(owner + "/"):
                    repos.setdefault(repo, {}).setdefault(kind, ref)
            if page * 100 >= result["total_count"] or not result["items"]:
                break
    return {"suggestions": repos, "limitations": sorted(set(gaps))}


def candidate_pr(profile, repo, number):
    """Co-authorship hints from an explicitly named PR, including unmerged commits."""
    if number < 1 or github("user")["login"].lower() != profile["identities"][0]:
        raise ValueError("check PR number and signed-in account")
    owner, name = repo.split("/")
    query = """query($owner:String!,$name:String!,$n:Int!) {
        repository(owner:$owner,name:$name) { nameWithOwner
          pullRequest(number:$n) { createdAt author {login}
            commits(first:100) { pageInfo {hasNextPage}
              nodes {commit { oid authoredDate authors(first:30) {
                pageInfo {hasNextPage} nodes { user {login} }
              }}}
            }
          }
        }
    }"""
    result = _read_github(["gh", "api", "--hostname", "github.com", "graphql",
                           "-f", "query=" + query, "-f", "owner=" + owner,
                           "-f", "name=" + name, "-F", "n=" + str(number)])
    if result.get("errors"):
        raise ValueError("incomplete PR metadata, check access")
    target = result["data"]["repository"]
    if not target or target["nameWithOwner"].lower() != repo or not target["pullRequest"]:
        raise ValueError("repository moved or PR inaccessible")
    pr = target["pullRequest"]
    start = since(profile["years"])
    evidence = {}
    limited = pr["commits"]["pageInfo"]["hasNextPage"]
    login = (pr["author"] or {}).get("login", "").lower()
    if login in profile["identities"] and pr["createdAt"][:10] >= start:
        evidence["PR author"] = number
    for item in pr["commits"]["nodes"]:
        commit = item["commit"]
        authors = commit["authors"]
        limited |= authors["pageInfo"]["hasNextPage"]
        if commit["authoredDate"][:10] < start:
            continue
        for index, row in enumerate(authors["nodes"]):
            if not row or not row.get("user"):
                limited = True
            elif row["user"]["login"].lower() in profile["identities"]:
                evidence.setdefault("coauthor" if index else "author", commit["oid"])
    return {"candidate": repo, "contributions": evidence, "incomplete": limited, "since": start}

"""Render the bundled command reference without loading a workspace or review helpers."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
PREFIX = {"codex": "$", "claude": "/"}
FLAGS = {"-h", "--help"}


def bundled(path):
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        raise ValueError("Missing installation file")
    return path.read_text(encoding="utf-8")


def version():
    # The release tree places shared/ one level below VERSION. Installs flatten it.
    root = ROOT.parent if ROOT.name == "shared" else ROOT
    value = bundled(root / "VERSION").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError("Invalid installed version")
    return "Git Gauntlet " + value


def render(client, args):
    args = [a.casefold() for a in args]
    if args in (["version"], ["--version"]):
        return version()
    if args and args[0] == "help":
        args.pop(0)
    topic = " ".join(a for a in args if a not in FLAGS)
    text = bundled(ROOT / "references" / "help.md")
    intro, *parts = text.strip().split("\n## ")
    if not parts:
        raise ValueError("Missing command sections")
    sections = {}
    overview = [intro.split("\n", 1)[1].strip()]
    for part in parts:
        title, body = part.strip().split("\n", 1)
        commands = [line for line in body.splitlines() if line.startswith("- `git-gauntlet ")]
        if not commands:
            raise ValueError("Missing commands")
        overview.append("## " + title + "\n\n" + "\n".join(commands))
        section = "## " + part.strip()
        sections[title.casefold()] = section
        for line in commands:
            name = line.split("`")[1].split(" ", 1)[1]
            key = re.split(r" [<\[]", name, maxsplit=1)[0]
            if not key.startswith("<"):
                sections[key.casefold()] = section
    if topic in ("linked", "adaptive", "comprehensive"):
        topic = "review"
    if topic in ("refresh", "context"):
        topic = "profile"
    if topic and topic not in sections:
        overview.insert(0, "Unknown help topic. Choose a command below. No action was taken.")
    if topic in sections:
        content = sections[topic] + "\n\nSee all commands with `git-gauntlet help`."
    else:
        overview.append("For examples try `git-gauntlet help review` or `git-gauntlet knowledge --help`. "
                        "Both `-h` and `--help` work.")
        content = "\n\n".join(overview)
    return "# " + version() + "\n\n" + content.replace("`git-gauntlet ", "`" + PREFIX[client] + "git-gauntlet ")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in PREFIX:
        sys.exit("Usage: help.py codex|claude [help [topic] | version]")
    try:
        print(render(sys.argv[1], sys.argv[2:]))
    except (OSError, ValueError):
        sys.exit("Bundled help or version unavailable. Check the installation before continuing.")

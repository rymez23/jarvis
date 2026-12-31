"""
CODING: lets Claude write code, in one folder at a time, in a way you can undo.

claude_code.py asks for your yes and starts Claude. This file decides three things first:

  1. WHAT KIND OF JOB IT IS (see plan). There are four:

       general   research and writing. Claude can search the web and sees no files.
       read      "explain my code". Claude can read your project, and nothing else.
       change    "fix the bug in my app". Claude can also edit and add files there.
       build     "make a landing page". Claude writes files in a brand-new folder.

  2. WHERE. A change goes to the project folder in settings.json. If there isn't one, or you say
     "the website you made", it goes to the last thing Claude built.

  3. HOW TO UNDO IT. Git, the tool that keeps a project's history, must have a copy of every file
     before Claude may change any. So a project with uncommitted changes is refused. Files git
     ignores have no copy to go back to (and are often passwords), so Claude can't touch those.

Claude never runs the code it writes. Look through it before you run it, as with any code
you didn't write yourself.
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

TOOLS = {"general": "WebSearch",                        # the web OR files, never both
         "read": "Read,Glob,Grep",
         "change": "Read,Glob,Grep,Edit,Write",
         "build": "Read,Glob,Grep,Edit,Write"}
WRITES = ("change", "build")

STYLE = (" This is a coding job. Put the finished code in files with your tools and don't paste it into the "
         "answer. You can't run commands, so check the code by reading it. In the full answer, say which files "
         "you made or changed, how to run them, and that they haven't been run yet.")

# ---------------------------------------------------------------- what kind of job is it?

THING = (r"(?:code|codebase|project|repo|repository|script|app|application|files?|program|tests?|function|class|bug|"
         r"website|site|web ?page|landing page|page|game|bot|api|extension|component|database|python|javascript|"
         r"typescript|html|css|java|sql)\b")
# "a plan for my app" is writing, not coding
PAPER = (r"(?:plan|report|essay|summary|list|guide|comparison|article|post|email|description|explanation|review|"
         r"idea|ideas|name|names|proposal|outline|strategy|tutorial|copy|speech|letter|study|market|budget)\b")
MINE = r"(?:my|the|this|our|that|your)"

# "make me a simple landing page": a verb, then the thing itself within a few words
NEW = re.compile(r"^(?:make|build|write|create|code|develop|program)\b (?:me |us )?"
                 rf"(?:(?!(?:for|about|of|on|to|in|into|my|our|this|that|the|from|{PAPER})\b)[\w'+#.-]+,? ){{0,5}}?"
                 rf"{THING}(?!,? {PAPER})", re.I)
# "... in my app": the new thing belongs inside something that exists
INSIDE = re.compile(rf"\b(?:in|into|to|on|inside|tests? for) {MINE} (?:[\w'-]+ ){{0,3}}?{THING}", re.I)
CHANGE = re.compile(r"(?:^|\band )(?:fix|add|change|edit|update|refactor|rename|remove|delete|improve|implement|rewrite|"
                    r"clean up|debug|finish|convert|replace|make|build|write|create|put|move|style|redesign)\b", re.I)
EXISTING = re.compile(rf"\b{MINE} (?:[\w'-]+ ){{0,3}}?{THING}", re.I)
PAPERWORK = re.compile(rf"^\w+ (?:me |us )?(?:(?:a|an|the|my|some) )?(?:[\w'-]+ ){{0,2}}?{PAPER}", re.I)
HANDS_OFF = re.compile(r"\b(?:don't|do not|without|never) (?:\w+ )?(?:chang|edit|touch|modify|writ)", re.I)
# Reading a project: a shorter list than THING, so "sum up the website example.com" stays a web job
PROJECT = re.compile(rf"\b{MINE} (?:\w+ ){{0,3}}(?:code|codebase|project|repo|repository|script|app|files?|folder|"
                     r"program|tests?|function|bug)\b", re.I)
BUILT = re.compile(r"\b(?:you|claude|he|it) (?:just |already )?(?:made|built|wrote|created|coded)\b"
                   r"|\b(?:last|latest) (?:build|website|app|project|game|script)\b", re.I)


def plan(task: str, folder: Path | None, built: Path | None) -> tuple[str, Path | None]:
    """The kind of job, and the folder it's about. A change with nowhere to go gets no folder."""
    task = re.sub(r"^(?:please |go and |go )+", "", task.strip().replace("\u2019", "'"), flags=re.I)
    target = built if built and BUILT.search(task) else folder or built
    if not PAPERWORK.match(task) and not HANDS_OFF.search(task):
        new = NEW.match(task)
        if new and not (target and INSIDE.search(task)):
            return "build", None                         # its folder is chosen by new_folder()
        if CHANGE.search(task) and EXISTING.search(task):
            return "change", target
    if target and (PROJECT.search(task) or BUILT.search(task)):
        return "read", target
    return "general", None


def new_folder(parent: Path, task: str, now: datetime) -> Path:
    """An unused name such as 2026-12-31-landing-page-bakery. Doesn't create it."""
    skip = {"make", "build", "write", "create", "code", "develop", "program", "me", "us", "a", "an", "the", "for",
            "my", "with", "that", "and", "to", "of", "in", "please", "some"}
    words = [w for w in re.findall(r"[a-z0-9]+", task.lower()) if w not in skip][:4]
    name = "-".join([now.date().isoformat(), *words])[:60]
    path, number = parent / name, 2
    while path.exists():
        path, number = parent / f"{name}-{number}", number + 1
    return path


def last_built(lines: list[dict]) -> Path | None:
    """The newest folder Claude built that still exists, from the log."""
    for line in reversed(lines):
        if line.get("kind") == "build" and line.get("folder") and Path(line["folder"]).is_dir():
            return Path(line["folder"])
    return None


# ---------------------------------------------------------------- git: the way back

def git(folder: Path, *args: str) -> str | None:
    """What a git command printed, or None if it failed or git isn't installed."""
    try:
        done = subprocess.run(["git", *args], cwd=folder, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def cant_undo(folder: Path) -> str | None:
    """What to say if changes here couldn't be undone, else None."""
    if git(folder, "rev-parse", "--verify", "HEAD") is None:
        return (f"I can't let Claude change {folder.name}, because git has no saved copy of it to go back to. "
                "Commit it to git first.")
    if git(folder, "status", "--porcelain", "--", ".") != "":
        return (f"{folder.name} has changes that aren't committed to git yet. "
                "Commit them first, so that Claude's changes can be undone on their own.")
    return None


def save_point(folder: Path) -> None:
    """Commit everything in a folder Claude built. Never used on your own projects:
    what goes into their history is up to you."""
    if not (folder / ".git").exists():
        git(folder, "init")
    git(folder, "add", "-A")
    git(folder, "-c", "user.name=Jarvis", "-c", "user.email=jarvis@localhost", "-c", "commit.gpgsign=false",
        "commit", "-m", "Before Claude's next change")       # does nothing if nothing has changed


def off_limits(folder: Path) -> str:
    """Claude Code settings (as JSON) that lock password files and everything git ignores."""
    paths = ["**/.env", "**/.env.*"]
    ignored = git(folder, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory") or ""
    for path in filter(None, ignored.split("\0")):
        path = re.sub(r"([\\*?\[\]!#()])", r"\\\1", path)    # these have a meaning in a rule
        paths.append(f"./{path}**" if path.endswith("/") else f"./{path}")
    return json.dumps({"permissions": {"deny": [f"{tool}({path})" for path in paths for tool in ("Read", "Edit")]}})


def files_touched(kind: str, folder: Path) -> list[str]:
    """The files a finished job made or changed."""
    if kind == "build":
        return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    lines = (git(folder, "status", "--porcelain", "-z", "-uall", "--", ".") or "").split("\0")
    return sorted(line[3:] for line in lines if line)

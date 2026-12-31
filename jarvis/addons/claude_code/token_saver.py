"""
TOKEN SAVER: keeps hand-offs small, so they use less of your plan (or, one day, less money).

A token is a piece of a word. AIs measure work in tokens: the ones they read, plus the
ones they write. Written tokens cost about five times as much as read ones.

How Jarvis saves them, biggest saving first:

  1. DON'T SEND IT     His own model does the easy work. That uses none of Claude's tokens.
  2. DON'T SEND TWICE  The same job within a week gets the saved answer (find_saved below).
  3. SEND LESS         Claude gets the job only, not your conversation or notes.
  4. ASK FOR LESS      Claude is told to be brief, and a mid-priced model does the work.
  5. STOP IN TIME      Each job and each day has a size limit (budget below).

Size is measured in "API value": what Claude Code estimates the work would cost at pay-per-use
prices. On a Claude plan you aren't charged it. It's a fair ruler, because it counts
expensive tokens as bigger than cheap ones.

Everything here reads the log that claude_code.py writes. Nothing here uses the internet.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

SMALLEST_JOB = 0.05        # with less than this left today, a job would stop before it got anywhere

# Words that don't change what a job means
FILLER = {"a", "an", "the", "please", "me", "for", "to", "of", "some", "just", "can", "you"}

USAGE = re.compile(r"\bhow (?:much|many)\b.*\b(?:claude|tokens?|hand ?offs?)\b.*\b(?:used?|using|spent|spend|cost|sent)\b"
                   r"|\b(?:token|claude) (?:usage|report)\b", re.I)


def same_job(task: str) -> list[str]:
    """The words that matter: 'Please write me a plan.' and 'write a plan' come out equal.
    The match is strict on purpose. A wrong saved answer is worse than a few extra tokens."""
    task = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", task.lower())            # "five-page" = "five page"
    return [w for w in re.findall(r"[\w$%+#.-]*\w", task) if w not in FILLER]


def when(line: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(line["time"])
    except (KeyError, TypeError, ValueError):
        return None


def find_saved(lines: list[dict], task: str, now: datetime, days: float) -> dict | None:
    """The newest finished job that asked for the same thing, if it's recent enough.
    Jobs that read a folder never count, because the files may have changed since."""
    wanted = same_job(task)
    for line in reversed(lines):
        made = when(line)
        if (line.get("status") == "done" and line.get("answer") and not line.get("folder")
                and made and now - made <= timedelta(days=days) and same_job(str(line.get("task", ""))) == wanted):
            return line
    return None


def value_today(lines: list[dict], now: datetime, job_cap: float) -> float:
    """The API value used today. A job that never reported back counts as a full-size one:
    guessing high can only stop you early, never let you go over."""
    today = [x for x in lines if (made := when(x)) and made.date() == now.date()]
    started = sum(1 for x in today if x.get("status") == "started")
    ended = [x for x in today if x.get("status") in ("done", "failed", "timed out", "stopped")]
    known = sum(job_cap if x.get("api_value_usd") is None else float(x["api_value_usd"]) for x in ended)
    return known + max(0, started - len(ended)) * job_cap


def budget(lines: list[dict], now: datetime, job_cap: float, daily_cap: float) -> float:
    """How big the next job may be. 0 means today's allowance is used up."""
    left = min(job_cap, daily_cap - value_today(lines, now, job_cap))
    return round(left, 2) if left >= SMALLEST_JOB else 0.0


def tokens(usage) -> int:
    """All tokens in one job: read (new or from Claude's cache) and written."""
    if not isinstance(usage, dict):
        return 0
    return sum(usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                           "cache_read_input_tokens", "output_tokens"))


def report(lines: list[dict], now: datetime) -> str:
    """This month in a sentence or two, to say out loud."""
    month = [x for x in lines if (made := when(x)) and (made.year, made.month) == (now.year, now.month)]
    sent = sum(1 for x in month if x.get("status") == "started")
    reused = sum(1 for x in month if x.get("status") == "reused")
    if not sent and not reused:
        return "I haven't sent Claude anything this month."
    used = sum(x.get("tokens") or 0 for x in month)
    value = sum(float(x.get("api_value_usd") or 0) for x in month)
    text = (f"This month I've sent Claude {sent} job{'s' if sent != 1 else ''}, using about {used:,} tokens. "
            f"At pay-per-use prices that would be roughly ${value:.2f}, but your plan covers it.")
    if reused:
        text += f" I reused a saved answer {reused} time{'s' if reused != 1 else ''}."
    return text

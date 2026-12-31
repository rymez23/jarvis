"""
Tests for the Claude Code add-on. A pretend program stands in for the real one,
so nothing is sent anywhere.
Run with:  python -m pytest
"""
import json
import subprocess
import sys
from datetime import datetime

import pytest

from .. import claude_code
from ..claude_code import ClaudeCode, command, run_program, safe_env, summary

SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai"}
GOOD = {"is_error": False, "result": "It costs **ten** dollars.\n\nLong details.", "total_cost_usd": 0.12,
        "usage": {"input_tokens": 1000, "cache_read_input_tokens": 200, "output_tokens": 300}}


class Program:
    """Pretends to be Claude Code, and remembers how it was started."""
    def __init__(self, reply=GOOD, status=SIGNED_IN):
        self.reply, self.status, self.jobs = reply, status, []

    def __call__(self, args, cwd, text, timeout):
        if "auth" in args:
            return json.dumps(self.status)
        self.jobs.append((args, cwd, text))
        if isinstance(self.reply, BaseException):
            raise self.reply
        return self.reply if isinstance(self.reply, str) else json.dumps(self.reply)


def make(tmp_path, program=None, **options):
    program = program or Program()
    addon = ClaudeCode("claude", save_to=tmp_path / "handoffs", runner=program, show=lambda text: None,
                       clock=lambda: datetime(2026, 12, 31, 9, 0), **options)
    addon.program_ran = program
    return addon


def log(addon):
    path = addon.save_to / "log.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


@pytest.mark.parametrize("said, task", [
    ("Ask Claude to compare three pricing plans.", "compare three pricing plans."),
    ("Hey Jarvis, please have Claude write a study plan", "write a study plan"),
    ("ask cloud to review my code", "review my code"),              # how speech-to-text hears it
    ("Hand this off to Claude: draft a report", "draft a report"),
    ("use Claude Code to explain my project", "explain my project"),
    ("ask cloud about pricing", "pricing"),
    ("use cloud storage for my photos", None),
    ("Who is Claude Monet?", None),
    ("what's the weather", None),
])
def test_which_requests_are_for_claude(tmp_path, said, task):
    assert make(tmp_path).match(said) == ({"task": task} if task else None)


def test_nothing_is_sent_until_you_say_yes(tmp_path):
    addon = make(tmp_path)
    question = addon.run("compare plans")
    assert "compare plans" in question and question.endswith("Shall I send it?")
    assert addon.program_ran.jobs == [] and log(addon) == []
    said = addon.answer("Yes, please.")
    assert said.startswith("It costs ten dollars.") and "saved" in said
    assert [text for _args, _cwd, text in addon.program_ran.jobs] == ["compare plans"]     # the task and nothing else
    assert addon.answer("yes") is None                               # one yes, one job


@pytest.mark.parametrize("said, reply", [("no thanks", "Very good. I haven't sent it."), ("Don't.", "Very good. I haven't sent it."),
                                         ("yes but make it shorter", None), ("thank you", None),
                                         ("Okay, thanks.", None), ("what time is it", None)])
def test_anything_but_a_plain_yes_drops_the_job(tmp_path, said, reply):
    addon = make(tmp_path)
    addon.run("compare plans")
    assert addon.answer(said) == reply
    assert addon.answer("yes") is None and addon.program_ran.jobs == []


def test_a_polite_yes_is_still_a_yes(tmp_path):
    addon = make(tmp_path)
    addon.run("compare plans")
    addon.answer("Yes, thank you.")
    assert len(addon.program_ran.jobs) == 1


def test_an_old_offer_expires(tmp_path):
    now = [0.0]
    addon = make(tmp_path, timer=lambda: now[0])
    addon.run("compare plans")
    now[0] = 301
    assert "expired" in addon.answer("yes") and addon.program_ran.jobs == []


def test_web_or_files_but_never_both_and_no_commands():
    files = ["Read", "Glob", "Grep"]
    for kind, expected in (("general", ["WebSearch"]), ("read", files),
                           ("change", files + ["Edit", "Write"]), ("build", files + ["Edit", "Write"])):
        args = command("claude", kind, 30, "sonnet", 0.5)
        tools = next(a for a in args if a.startswith("--tools=")).removeprefix("--tools=").split(",")
        assert tools == expected
        assert "--restricted" in args and "--strict-mcp-config" in args


def test_project_jobs_read_the_folder_and_others_get_an_empty_one(tmp_path):
    addon = make(tmp_path, folder=str(tmp_path))
    addon.run("explain my login code")
    addon.answer("yes")
    addon.run("compare plans")
    addon.answer("yes")
    (_a, project, _t), (_b, other, _u) = addon.program_ran.jobs
    assert project == str(tmp_path) and other != str(tmp_path)


def test_missing_folder_is_reported(tmp_path):
    addon = make(tmp_path, folder=str(tmp_path / "gone"))
    assert "can't find" in addon.run("explain my code") and addon.waiting is None


def test_daily_limit_and_log(tmp_path):
    addon = make(tmp_path, daily_limit=1)
    addon.run("one")
    addon.answer("yes")
    assert [x["status"] for x in log(addon)] == ["started", "done"]
    assert log(addon)[1]["api_value_usd"] == 0.12
    assert (addon.save_to / log(addon)[1]["answer"]).read_text(encoding="utf-8").endswith("Long details.\n")
    assert "limit of 1" in addon.run("two") and addon.answer("yes") is None


def test_no_log_means_no_job(tmp_path):
    (tmp_path / "handoffs").write_text("a file is in the way")
    addon = make(tmp_path)
    addon.run("one")
    assert "couldn't write to my log" in addon.answer("yes") and addon.program_ran.jobs == []


@pytest.mark.parametrize("status, says", [({"loggedIn": False}, "isn't signed in"),
                                          ({"loggedIn": True, "authMethod": "api_key"}, "could cost money"), ({}, "isn't signed in")])
def test_only_a_claude_plan_is_used(tmp_path, status, says):
    addon = make(tmp_path, Program(status=status))
    addon.run("one")
    assert says in addon.answer("yes") and addon.program_ran.jobs == []


def test_api_keys_are_hidden_from_claude_code():
    env = {"PATH": "x", "ANTHROPIC_API_KEY": "k", "anthropic_auth_token": "t", "CLAUDE_CODE_USE_BEDROCK": "1"}
    assert safe_env(env) == {"PATH": "x"}


@pytest.mark.parametrize("reply, says, status", [
    ({"is_error": True, "result": "usage limit"}, "couldn't finish", "failed"),
    ({"is_error": False, "result": ""}, "couldn't finish", "failed"),
    ("not json", "couldn't finish", "failed"),
    (OSError("gone"), "couldn't start", "failed"),
    (subprocess.TimeoutExpired("claude", 1), "too long", "timed out"),
    (KeyboardInterrupt(), "stopped that job", "stopped"),
])
def test_failures_are_said_and_logged(tmp_path, reply, says, status):
    addon = make(tmp_path, Program(reply))
    addon.run("one")
    assert says in addon.answer("yes") and log(addon)[-1]["status"] == status


def test_too_long_or_empty(tmp_path):
    addon = make(tmp_path)
    assert "too long" in addon.run("x" * 5000) and "What would you like" in addon.run(" ")
    assert addon.waiting is None


def test_run_program_really_passes_the_text(tmp_path):
    echo = [sys.executable, "-c", "import sys, os; print(sys.stdin.read(), os.getcwd())"]
    assert run_program(echo, str(tmp_path), "caf\u00e9", 20).strip().startswith("caf")


def test_summary_is_short_and_plain():
    assert summary("# **Hi** there\nfriend\n\nmore") == "Hi there friend"
    assert len(summary("word " * 300)) <= 403


def test_create_needs_claude_code(monkeypatch):
    monkeypatch.setattr(claude_code, "find_claude", lambda: None)
    with pytest.raises(ImportError):
        claude_code.create({})

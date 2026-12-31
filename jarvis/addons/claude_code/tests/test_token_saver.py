"""
Tests for the token saver.
Run with:  python -m pytest
"""
from datetime import datetime

import pytest

from ..token_saver import USAGE, budget, find_saved, report, same_job, tokens
from .test_claude_code import Program, log, make

NOW = datetime(2026, 12, 31, 9, 0)


def line(status, time="2026-12-31T08:00:00", **more):
    return {"status": status, "time": time, "task": "write a plan", "folder": "", "answer": "a.md", **more}


def do(addon, request):
    """Ask for a job the way Jarvis does, and say yes if he offers to send it."""
    said = addon.run(**addon.match(request))
    return addon.answer("yes") if said.endswith("Shall I send it?") else said


def test_same_job_is_strict():
    assert same_job("Please write me a plan.") == same_job("write a plan")
    assert same_job("a five-page plan") == same_job("five page plan")
    assert same_job("write a plan for 2026") != same_job("write a plan for 2027")
    assert same_job("compare A to B plans") != same_job("compare plans")


def test_a_repeated_job_uses_no_tokens(tmp_path):
    addon = make(tmp_path)
    do(addon, "ask Claude to compare plans")
    said = do(addon, "Ask Claude to compare the plans, please")
    assert "already answered" in said and "ten dollars" in said
    assert len(addon.program_ran.jobs) == 1 and log(addon)[-1]["status"] == "reused"
    do(addon, "ask Claude again to compare plans")
    assert len(addon.program_ran.jobs) == 2


def test_saved_answers_are_skipped_when_old_deleted_or_about_files(tmp_path):
    assert find_saved([line("done")], "write a plan", NOW, 7)
    assert not find_saved([line("done", "2026-12-20T08:00:00")], "write a plan", NOW, 7)
    assert not find_saved([line("done", folder="x")], "write a plan", NOW, 7)
    assert not find_saved([line("failed")], "write a plan", NOW, 7)
    addon = make(tmp_path)
    do(addon, "ask Claude to compare plans")
    for f in addon.save_to.glob("*.md"):
        f.unlink()
    do(addon, "ask Claude to compare plans")
    assert len(addon.program_ran.jobs) == 2


def test_budget_shrinks_and_runs_out():
    assert budget([], NOW, 0.5, 1.5) == 0.5
    used = [line("started"), line("done", api_value_usd=1.2)]
    assert budget(used, NOW, 0.5, 1.5) == 0.3
    assert budget(used + [line("started")], NOW, 0.5, 1.5) == 0        # never reported back: counted in full
    assert budget([line("started"), line("timed out", api_value_usd=None)], NOW, 0.5, 0.9) == 0.4
    assert budget([line("done", "2026-12-30T08:00:00", api_value_usd=9)], NOW, 0.5, 1.5) == 0.5      # yesterday


def test_the_limits_reach_claude_code_and_stop_jobs(tmp_path):
    addon = make(tmp_path, daily_cap=0.6)
    do(addon, "ask Claude to do one")
    args = addon.program_ran.jobs[0][0]
    assert args[args.index("--max-budget-usd") + 1] == "0.50" and args[args.index("--model") + 1] == "sonnet"
    addon.job_cap = 0.05
    addon.daily_cap = 0.13
    assert "used up" in do(addon, "ask Claude to do two") and len(addon.program_ran.jobs) == 1


def test_a_job_over_the_size_limit_is_explained(tmp_path):
    addon = make(tmp_path, Program({"is_error": True, "subtype": "error_max_budget_usd", "total_cost_usd": 0.51}))
    assert "size limit" in do(addon, "ask Claude to do it") and log(addon)[-1]["api_value_usd"] == 0.51


def test_monthly_report(tmp_path):
    addon = make(tmp_path)
    assert "haven't sent" in addon.answer("How many tokens have you used with Claude? How much was spent?")
    do(addon, "ask Claude to do one")
    do(addon, "ask Claude to do one")
    said = addon.answer("how many tokens has Claude used?")
    assert "1 job," in said and "1,500 tokens" in said and "$0.12" in said and "reused a saved answer 1 time." in said


@pytest.mark.parametrize("said, yes", [("How much of Claude have I used this month?", True), ("token usage", True),
                                       ("what can Claude be used for in biology", False), ("how much does a car cost", False)])
def test_usage_questions(said, yes):
    assert bool(USAGE.search(said)) == yes


def test_tokens_and_report_cope_with_missing_numbers():
    assert tokens(None) == 0 and tokens({"input_tokens": None, "output_tokens": 2}) == 2
    assert "0 tokens" in report([line("started"), {"status": "done"}, {}], NOW)

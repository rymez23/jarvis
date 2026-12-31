"""
Tests for coding jobs: which kind a job is, where it may write, and how to undo it.
Git is real here, in temporary folders. Claude Code is a pretend program.
"""
import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from .. import coding
from .test_claude_code import GOOD, SIGNED_IN, log, make

MINE, BUILT = Path("mine"), Path("built")
needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git isn't installed")


class Coder:
    """Pretends to be Claude Code writing files in the folder it was started in."""
    def __init__(self, files, reply=GOOD):
        self.files, self.reply, self.jobs = files, reply, []

    def __call__(self, args, cwd, text, timeout):
        if "auth" in args:
            return json.dumps(SIGNED_IN)
        rules = json.loads(Path(args[args.index("--settings") + 1]).read_text(encoding="utf-8"))
        self.jobs.append((args, Path(cwd), rules["permissions"]["deny"]))
        for name, content in self.files.items():
            path = Path(cwd, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        if isinstance(self.reply, BaseException):
            raise self.reply
        return json.dumps(self.reply)


def project(tmp_path):
    folder = tmp_path / "my-app"
    folder.mkdir()
    (folder / "app.py").write_text("x = 1\n")
    (folder / ".gitignore").write_text("data.db\nlogs/\n")
    coding.save_point(folder)
    return folder


@pytest.mark.parametrize("task, kind, where", [
    ("build me a simple landing page for a bakery", "build", None),
    ("make a website for my dog walking business", "build", None),
    ("write a Python script that renames photos", "build", None),
    ("write some code to sort a list", "build", None),
    ("fix the bug in my login code", "change", MINE),
    ("add a contact form to my website", "change", MINE),
    ("create a settings page in my app", "change", MINE),
    ("find and fix the bug in my code", "change", MINE),
    ("write tests for my code", "change", MINE),
    ("make the header blue on the website you made", "change", BUILT),
    ("explain my code", "read", MINE),
    ("review my code but don't change it", "read", MINE),
    ("explain the game you built", "read", BUILT),
    ("write a plan for my app", "read", MINE),
    ("write a business plan for a bakery", "general", None),
    ("make a website plan", "general", None),
    ("write a report comparing app builders", "general", None),
    ("compare three pricing plans", "general", None),
    ("summarize the website example.com", "general", None),
])
def test_kinds_of_job(task, kind, where):
    assert coding.plan(task, MINE, BUILT) == (kind, where)


def test_without_a_project_folder():
    assert coding.plan("add a menu to the website", None, BUILT) == ("change", BUILT)      # the last thing it built
    assert coding.plan("fix my code", None, None) == ("change", None)
    assert coding.plan("explain my code", None, None) == ("general", None)


def test_a_change_with_no_folder_isnt_offered(tmp_path):
    addon = make(tmp_path)
    assert "which project" in addon.run("fix my code") and addon.waiting is None


def test_a_build_gets_its_own_new_folder(tmp_path):
    coder = Coder({"index.html": "<h1>Hi</h1>", "css/style.css": ""})
    addon = make(tmp_path, coder, builds=str(tmp_path / "builds"))
    question = addon.run("make a landing page")
    assert "write files in a new folder" in question and not (tmp_path / "builds").exists()     # nothing before the yes
    said = addon.answer("yes")
    folder = tmp_path / "builds" / "2026-12-31-landing-page"
    assert coder.jobs[0][1] == folder and (folder / "css" / "style.css").exists()
    assert "2 files were made" in said and "hasn't been run" in said
    addon.run("make a landing page")                             # never reused, never written over
    addon.answer("yes")
    assert coder.jobs[1][1].name == "2026-12-31-landing-page-2"
    assert [x["kind"] for x in log(addon)] == ["build"] * 4


@needs_git
def test_a_build_can_be_changed_later_and_undone(tmp_path):
    coder = Coder({"index.html": "one"})
    addon = make(tmp_path, coder, builds=str(tmp_path / "builds"))
    addon.run("make a landing page")
    addon.answer("yes")
    for version in ("two", "three"):
        coder.files = {"index.html": version}
        assert "change the files" in addon.run("change the landing page you made")
        assert "1 file was changed" in addon.answer("yes")
    folder = coder.jobs[-1][1]
    coding.git(folder, "stash", "push", "--include-untracked")
    assert (folder / "index.html").read_text() == "two"


@needs_git
def test_your_project_must_be_saved_in_git_first(tmp_path):
    folder = project(tmp_path)
    coder = Coder({"app.py": "x = 2\n", "new.py": ""})
    addon = make(tmp_path, coder, folder=str(folder))
    (folder / "app.py").write_text("half finished\n")
    assert "aren't committed" in addon.run("fix my code") and addon.waiting is None
    coding.git(folder, "checkout", "app.py")
    assert "read and change the files in my-app" in addon.run("fix my code")
    (folder / "app.py").write_text("edited before the yes\n")
    assert "aren't committed" in addon.answer("yes") and coder.jobs == []
    coding.git(folder, "checkout", "app.py")
    addon.run("fix my code")
    assert "2 files were changed" in addon.answer("yes")
    coding.git(folder, "stash", "push", "--include-untracked")                  # the undo it suggests
    assert (folder / "app.py").read_text() == "x = 1\n" and not (folder / "new.py").exists()


def test_a_folder_without_git_is_refused(tmp_path):
    (tmp_path / "loose").mkdir()
    addon = make(tmp_path, folder=str(tmp_path / "loose"))
    assert "no saved copy" in addon.run("fix my code") and addon.waiting is None


@needs_git
def test_files_git_ignores_are_locked(tmp_path):
    folder = project(tmp_path)
    (folder / "data.db").write_text("")
    (folder / "logs").mkdir()
    (folder / "logs" / "a.txt").write_text("")
    rules = json.loads(coding.off_limits(folder))["permissions"]["deny"]
    for rule in ("Read(**/.env)", "Edit(./data.db)", "Read(./data.db)", "Edit(./logs/**)"):
        assert rule in rules


@needs_git
def test_half_finished_changes_are_reported(tmp_path):
    folder = project(tmp_path)
    addon = make(tmp_path, Coder({"app.py": "half"}, KeyboardInterrupt()), folder=str(folder))
    addon.run("fix my code")
    assert "1 file was changed before it stopped" in addon.answer("yes")


def test_a_build_that_made_nothing_leaves_no_folder(tmp_path):
    addon = make(tmp_path, Coder({}, OSError("gone")), builds=str(tmp_path / "builds"))
    addon.run("make a landing page")
    assert "No files" in addon.answer("yes") and list((tmp_path / "builds").iterdir()) == []


def test_folder_names_are_safe():
    name = coding.new_folder(Path("nowhere"), "build a ../../evil: <game>", datetime(2026, 12, 31)).name
    assert name == "2026-12-31-evil-game"

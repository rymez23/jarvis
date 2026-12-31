"""
Tests for how the setup answers change the rest of Jarvis.
Run with:  python -m pytest
"""
import pytest

import jarvis.main as main
from jarvis.addons.setup_interview.setup_interview import SetupInterview
from jarvis.addons.web_search.web_search import WebSearch
from jarvis.main import connect_setup, hands_free, make_context, respond
from jarvis.tools import Actions
from tests.test_brain import DONE, call, scripted


@pytest.fixture
def jarvis(tmp_path):
    """Everything joined up, with a pretend search engine and app launcher."""
    class Parts:
        opened, searched = [], []
        setup = SetupInterview(tmp_path / "answers.json")
        web = WebSearch(search=lambda kind, query, count, engine: Parts.searched.append(query) or
                        [{"title": "t", "href": "https://example.com", "body": "b"}])
        actions = Actions(launcher=opened.append)
        addons = {"setup_interview": setup, "web_search": web}
    connect_setup(Parts.addons, Parts.actions)
    return Parts


def answer_setup(jarvis, **answers):
    jarvis.setup.answers = answers
    jarvis.setup.begin()
    jarvis.setup.answer("stop")


def test_the_interview_gets_every_message_and_skips_the_model(jarvis):
    brain, offered = scripted(DONE)
    for text in ("redo setup", "Robin", "what time is it"):       # a purpose, not a request for the time
        reply = respond(brain, jarvis.actions, text, None, jarvis.addons)
    assert "working towards" in reply.text and offered == []
    assert jarvis.setup.answers["purpose"] == "what time is it"


@pytest.mark.parametrize("mode, may_choose, may_be_asked", [("anytime", True, True), ("asked", False, True),
                                                            ("never", False, False)])
def test_web_rule(jarvis, mode, may_choose, may_be_asked):
    answer_setup(jarvis, web=mode)
    brain, offered = scripted(call("web_search", query="x"), DONE)       # the model tries to search anyway
    respond(brain, None, "who won?", None, jarvis.addons)
    assert ("web_search" in offered[0]) == may_choose and bool(jarvis.searched) == may_choose
    jarvis.searched.clear()
    respond(scripted(DONE, DONE)[0], None, "search the web for cats", None, jarvis.addons)
    assert jarvis.searched == (["cats"] if may_be_asked else [])
    assert ("no internet access" in make_context(jarvis.addons)()) == (mode == "never")


def test_apps_wait_for_a_yes_when_asked_to(jarvis):
    answer_setup(jarvis, check_first="yes")
    brain, _ = scripted(call("open_app", app="calculator"), DONE)
    ask = lambda text: respond(brain, jarvis.actions, text, None, jarvis.addons).text  # noqa: E731
    assert ask("open notepad") == "Shall I open notepad?" and jarvis.opened == []
    assert ask("Yes, please.") == "Opening notepad." and jarvis.opened == ["notepad.exe"]
    ask("open notepad")
    assert "closed" in ask("No.") and len(jarvis.opened) == 1
    assert ask("I need to do some sums") == "Shall I open calculator?"      # the model's idea: same rule
    ask("what time is it")                                                  # moving on drops it
    assert jarvis.actions.settle("anything") is None and len(jarvis.opened) == 1


def test_apps_open_straight_away_otherwise(jarvis):
    answer_setup(jarvis)
    respond(scripted(DONE)[0], jarvis.actions, "open notepad", None, jarvis.addons)
    assert jarvis.opened == ["notepad.exe"]


def test_redo_setup_cancels_a_job_waiting_for_a_yes(jarvis):
    class Handoff:
        tool, asks_first, waiting = {"type": "function", "function": {"name": "hand_off"}}, True, "a job"

        def answer(self, text):
            self.waiting = None

        def match(self, text):
            return None
    handoff = Handoff()
    respond(scripted(DONE)[0], None, "redo setup", None, {**jarvis.addons, "hand_off": handoff})
    assert handoff.waiting is None and jarvis.setup.listening




def test_hands_free_needs_no_wake_word_between_questions(jarvis, monkeypatch):
    events = []
    heard = iter(["Robin", "", "", "Gardening", "stop"])          # two silences in the middle

    class Ears:
        def listen(self, on_start=None):
            events.append("listen")
            return next(heard)

    class Wake:
        def wait_for_mic(self):
            events.append("wake")
            if events.count("wake") == 2:                         # setup is over: he waits to be woken
                raise KeyboardInterrupt
    monkeypatch.setattr("jarvis.wake.beep", lambda: None)
    hands_free(scripted(DONE)[0], None, Ears(), None, Wake(), None, jarvis.addons)
    assert events == ["listen", "listen", "listen", "wake", "listen", "listen", "wake"]
    assert jarvis.setup.answers == {"name": "Robin", "purpose": "Gardening"}


def test_typed_setup_command(jarvis, monkeypatch, capsys):
    answer_setup(jarvis, name="Robin")
    lines = iter(["/setup", "stop", "/quit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))
    main.chat(scripted(DONE)[0], addons=jarvis.addons)
    out = capsys.readouterr().out
    assert "Last time you said: Robin" in out and out.count("What should I call you?") == 1

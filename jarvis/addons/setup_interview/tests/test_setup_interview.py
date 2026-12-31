"""Tests for the interview itself. Run with:  python -m pytest"""
import json

import pytest

from jarvis.addons.setup_interview.setup_interview import QUESTIONS, SetupInterview, choose


@pytest.fixture
def setup(tmp_path):
    s = SetupInterview(tmp_path / "setup" / "answers.json")
    s.parts = {"web_search", "actions"}
    return s


def talk(setup, *lines):
    for line in lines:
        reply = setup.answer(line)
    return reply


ALL = ("Call me Robin.", "Planning my garden.", "Selling tomatoes", "Short, please.", "Only when I ask.", "Yes.")


def test_starts_by_itself_only_the_first_time(setup):
    assert "What should I call you?" in setup.opening() and setup.listening
    assert "All done" in talk(setup, *ALL)
    again = SetupInterview(setup.file)
    assert again.opening() == "" and not again.listening
    assert again.answers == {"name": "Robin", "purpose": "Planning my garden", "goal": "Selling tomatoes",
                             "length": "short", "web": "asked", "check_first": "yes"}


def test_answers_reach_the_model(setup):
    assert setup.instructions == ""
    setup.begin()
    talk(setup, *ALL)
    for words in ("Robin", "Planning my garden", "Selling tomatoes", "short answers"):
        assert words in setup.instructions


@pytest.mark.parametrize("text", ["redo setup", "Redo set-up.", "Let's redo setup.", "Jarvis, let\u2019s redo the setup",
                                  "Hey Jarvis, can you run setup again please?",
                                  "set up again", "start the setup interview", "ask me the setup questions again"])
def test_ways_to_ask_for_it_again(setup, text):
    assert "What should I call you?" in setup.answer(text)


@pytest.mark.parametrize("text", ["how do I set up a printer?", "start a timer", "remember to redo setup on Friday",
                                  "what is setup.py", "yes", "stop"])
def test_other_requests_pass_through(setup, text):
    assert setup.answer(text) is None and not setup.listening


def test_redo_offers_the_old_answers_and_can_change_one(setup):
    setup.begin()
    talk(setup, *ALL)
    assert "Last time you said: Robin" in setup.answer("redo setup")
    talk(setup, "keep", "Homework", "keep it", "clear", "keep", "no")
    assert setup.answers == {"name": "Robin", "purpose": "Homework", "goal": "Selling tomatoes",
                             "web": "asked", "check_first": "no"}


def test_moving_around(setup):
    setup.begin()
    assert "mainly want" in setup.answer("Skip.")
    assert "call you" in setup.answer("Go back.")
    assert "call you" in setup.answer("go back")              # already at the start
    assert "call you" in setup.answer("Say that again, please")


def test_stopping_keeps_the_answers_so_far_and_does_not_nag(setup):
    setup.opening()
    assert "Stopping" in talk(setup, "Robin", "stop")
    again = SetupInterview(setup.file)
    assert again.answers == {"name": "Robin"} and again.opening() == ""


def test_unclear_choices_are_asked_again(setup):
    setup.begin()
    reply = talk(setup, "skip", "skip", "skip", "purple")
    assert "didn't follow" in reply and "short answers" in reply
    web = next(q for q in QUESTIONS if q.key == "web")
    assert choose(web, "Anytime") == choose(web, "any time you like") == "anytime"
    assert choose(web, "only when I ask you") == "asked" and choose(web, "Never!") == "never"
    assert choose(web, "not always") is None                  # the opposite of "always"
    assert choose(web, "never, unless I ask") is None         # two choices at once


def test_questions_about_missing_parts_are_left_out(setup):
    setup.parts = set()
    setup.begin()
    assert "All done" in talk(setup, "skip", "skip", "skip", "skip")


def test_rules_are_announced_when_saved(setup):
    seen = []
    setup.on_change = lambda answers: seen.append(dict(answers))
    setup.begin()
    talk(setup, *ALL)
    assert seen == [setup.answers]


@pytest.mark.parametrize("content", ["{oops", "[]", '{"web": "sometimes"}', '{"name": 5}'])
def test_a_damaged_file_means_being_careful(tmp_path, capsys, content):
    file = tmp_path / "answers.json"
    file.write_text(content)
    s = SetupInterview(file)
    assert s.answers == {"web": "asked", "check_first": "yes"} and "can't be used" in capsys.readouterr().out
    assert file.read_text() == content                        # left alone, so it can be fixed


def test_a_file_edited_in_notepad_still_loads(tmp_path):
    file = tmp_path / "answers.json"
    file.write_bytes(b"\xef\xbb\xbf" + json.dumps({"name": "Robin"}).encode())
    assert SetupInterview(file).answers == {"name": "Robin"}


def test_failing_to_save_is_said_out_loud(tmp_path):
    (tmp_path / "blocked").write_text("a file where the folder should be")
    s = SetupInterview(tmp_path / "blocked" / "answers.json")
    s.begin()
    assert "couldn't save" in talk(s, "Robin", "stop") and s.answers == {"name": "Robin"}


def test_thanks_is_not_saved_as_an_answer(setup):
    setup.begin()
    for thanks in ("Thank you.", "Thanks, Jarvis!", "Okay, thank you so much."):
        reply = setup.answer(thanks)
        assert reply.startswith("You're welcome.") and "call you" in reply       # the same question again
    talk(setup, "Call me Robin, thank you.", "No, thank you.", "Writing thank you cards", "short, thanks", "skip",
         "No, thank you.")
    assert setup.answers == {"name": "Robin", "goal": "Writing thank you cards", "length": "short", "check_first": "no"}

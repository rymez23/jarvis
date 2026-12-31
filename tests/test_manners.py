"""Tests for the instant replies to courtesies. Run with:  python -m pytest"""
import pytest

from jarvis.main import respond
from jarvis.manners import COURTESIES, courtesy
from jarvis.tools import Actions
from tests.test_brain import DONE, scripted

THANKS, PRAISE, HELLO, NIGHT = (replies for _pattern, replies in COURTESIES)


@pytest.mark.parametrize("text, replies", [
    ("Thank you.", THANKS), ("Thank you, Jarvis!", THANKS), ("thanks", THANKS), ("Okay, thank you so much.", THANKS),
    ("Thanks for your help, Jarvis.", THANKS), ("That\u2019s great, thank you.", THANKS),
    ("Good job, thank you", THANKS), ("Jarvis, thank you", THANKS), ("Good job, Jarvis.", PRAISE),
    ("Hello Jarvis", HELLO), ("Good morning.", HELLO), ("Hey, Jarvis.", HELLO), ("Good night, Jarvis.", NIGHT)])
def test_courtesies_skip_the_model(text, replies):
    brain, offered = scripted(DONE)
    assert respond(brain, Actions(), text).text in replies
    assert offered == [] and brain.history[0]["content"] == text       # remembered, but the model wasn't asked


@pytest.mark.parametrize("text", ["Thanks, what time is it?", "Thanks, but that's wrong", "No, thank you",
                                  "Write a thank you note", "How do I say thank you in French?", "okay", "Jarvis",
                                  "Hello, open notepad", "good morning brief"])
def test_anything_more_is_handled_as_usual(text):
    assert courtesy(text) is None


def test_thanks_and_the_check_before_opening_an_app():
    opened = []
    actions = Actions(launcher=opened.append)
    actions.ask_first = True
    ask = lambda text: respond(scripted(DONE)[0], actions, text).text  # noqa: E731
    for polite in ("Thank you.", "Okay, thanks."):                     # polite, but not a clear yes
        ask("open notepad")
        assert ask(polite) in THANKS and opened == []
    assert ask("open notepad") == "Shall I open notepad?"
    assert ask("Yes, thank you.") == "Opening notepad." and opened == ["notepad.exe"]

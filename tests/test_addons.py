"""
Tests for how Jarvis finds and uses add-ons (the folders in jarvis/addons).
Run with:  python -m pytest
"""
import pytest

from jarvis.addons import load_addons
from jarvis.brain import Brain
from jarvis.main import load_settings, make_context, respond
from jarvis.memory import Memory
from jarvis.tools import TOOLS, Actions
from tests.test_brain import FakeOllama, server  # noqa: F401  (server is a pytest fixture)


class FakeSearch:
    tool = {"type": "function", "function": {"name": "web_search"}}
    instructions = "Search when unsure."

    def __init__(self):
        self.ran = []

    def match(self, text):
        return {"query": text[7:]} if text.startswith("google ") else None

    def run(self, query):
        self.ran.append(query)
        return f"results for {query}"


@pytest.fixture
def search():
    return FakeSearch()


def test_clear_request_searches_first_then_asks_the_model_once(server, search):
    reply = respond(Brain("m", "p", server), Actions(), "google laptop updates", None, {"web_search": search})
    assert search.ran == ["laptop updates"]                      # not the PC update action
    assert reply.text == "echo: results for laptop updates"
    assert len(FakeOllama.received) == 1                         # no "which tool?" step
    assert "tools" not in FakeOllama.received[0]                 # results can't set off another tool


def test_memory_and_actions_still_work_with_an_addon(server, search, tmp_path):
    addons = {"web_search": search}
    memory = Memory(folder=tmp_path, embed=lambda texts: [[1.0]] * len(texts))
    brain = Brain("m", "p", server)
    assert respond(brain, Actions(), "remember that google is a verb", memory, addons).text.startswith("Noted")
    assert respond(brain, Actions(), "what time is it", memory, addons).text.startswith("It's")
    assert search.ran == [] and FakeOllama.received == []


def test_model_is_offered_addon_tools_even_with_actions_off(server, search):
    respond(Brain("m", "p", server), Actions(), "who won?", None, {"web_search": search})
    assert FakeOllama.received[-1]["tools"] == TOOLS + [search.tool]
    respond(Brain("m", "p", server), None, "who won?", None, {"web_search": search})
    assert FakeOllama.received[-1]["tools"] == [search.tool]


def test_instructions_say_whether_there_is_internet(search):
    assert "Search when unsure." in make_context({"web_search": search})()
    assert "no internet" not in make_context({"web_search": search})()
    assert "no internet" in make_context({})()


def test_only_addons_turned_on_in_settings_are_loaded(capsys):
    assert load_addons({}) == {}
    assert load_addons({"addons": {"web_search": {"enabled": False}}}) == {}
    assert load_addons({"addons": {"not_there": {"enabled": True}}}) == {}      # says so, doesn't crash
    assert "not_there is off" in capsys.readouterr().out


def test_web_search_loads_when_its_package_is_installed():
    pytest.importorskip("ddgs")
    addon = load_addons(load_settings())["web_search"]
    assert addon.max_results == 3 and "web_search" in addon.instructions

"""
Tests for the web search add-on. Pretend results stand in for the internet.
Run with:  python -m pytest
"""
from pathlib import Path

import pytest

from ..web_search import ENGINES, WebSearch, query_from

PAGE = {"title": "Artemis III", "href": "https://www.nasa.gov/artemis", "body": "Launch is\n planned. " + "x " * 400}
STORY = {"title": "Rover news", "url": "https://bbc.co.uk/1", "date": "2026-12-29T08:00:00", "body": "It moved."}


def make(answers):
    """A WebSearch whose 'internet' is a dict: (kind, engine) -> results, or an error to raise."""
    asked, shown = [], []

    def fake(kind, query, count, engine):
        asked.append((kind, engine, query))
        got = answers.get((kind, engine), [])
        if isinstance(got, Exception):
            raise got
        return got
    web = WebSearch(search=fake, show=shown.append)
    web.asked, web.shown = asked, shown
    return web


@pytest.mark.parametrize("said, query", [
    ("Search the web for Artemis 3 launch date.", "Artemis 3 launch date"),
    ("Hey Jarvis, please search the internet for cheap flights", "cheap flights"),
    ("Can you look up the population of Springfield?", "the population of Springfield"),
    ("Google best pizza in Springfield", "best pizza in Springfield"),
    ("Look up Python 3.15 online", "Python 3.15"),
    ("do a web search on black holes", "black holes"),
    ("search the web for laptop updates", "laptop updates"),
    ("Look up the dentist in my notes", None),
    ("Search for updates on my computer", None),
    ("Look up fuel prices, then ask Claude to write a plan", "fuel prices"),
    ("Google Chrome", None),
    ("Open Google Chrome", None),
    ("Tell me about search engines", None),
    ("Search the web", None),
])
def test_spoken_requests(said, query):
    assert query_from(said) == query


def test_results_become_short_text_with_the_website():
    web = make({("text", "duckduckgo"): [PAGE] * 5})
    said = web.run("artemis")
    assert "1. Artemis III (nasa.gov): Launch is planned." in said
    assert said.count("nasa.gov") == 3 and len(said) < 1200       # 3 results, each cut short
    assert web.shown == ["  (searching the web for: artemis)"]     # you can see what was sent


def test_news_words_use_the_news_search_and_show_the_date():
    web = make({("news", "duckduckgo"): [STORY]})
    assert "Rover news (bbc.co.uk, 2026-12-29): It moved." in web.run("mars news")
    assert [a[0] for a in web.asked] == ["news"]


def test_second_engine_is_used_only_if_the_first_fails():
    web = make({("text", "duckduckgo"): RuntimeError("blocked"), ("text", "yahoo"): [PAGE]})
    assert "nasa.gov" in web.run("artemis")
    web = make({("text", "duckduckgo"): [PAGE], ("text", "yahoo"): [PAGE]})
    web.run("artemis")
    assert [a[1] for a in web.asked] == ["duckduckgo"]


def test_no_internet_says_so_instead_of_crashing():
    web = make({(kind, e): OSError("offline") for kind in ENGINES for e in ENGINES[kind]})
    assert "do not guess" in web.run("mars news")
    assert len(web.asked) == 4


def test_empty_and_huge_queries():
    web = make({})
    assert web.run("  ").startswith("No search was done") and web.asked == []
    web.run("word " * 500)
    assert len(web.asked[0][2]) <= 203


def test_folder_does_not_import_the_rest_of_jarvis():
    for file in Path(__file__).parents[1].glob("*.py"):
        code = file.read_text(encoding="utf-8")
        assert "import jarvis" not in code and "from jarvis" not in code and "from .." not in code

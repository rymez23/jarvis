"""
WEB SEARCH: lets Jarvis look something up on the internet.

The AI model still runs on this PC and can't reach the internet itself. This is
what happens instead:

  1. The model (or a phrase like "search the web for ...") gives us search words.
  2. This file sends ONLY those words to a search engine.
  3. The top few results come back as short text: title, website, summary.
  4. The model reads that text and words the answer.

Everything the add-on needs is in this folder, and nothing here imports the rest
of Jarvis, so the folder can be copied into another project as it is.

SAFETY
  - Only the search words leave the PC: no notes, no conversation, no audio.
  - Each search is printed on screen, so you always see what was sent.
  - It reads the search engine's summaries. It never opens the web pages.

Needs one free package, ddgs (see requirements.txt). No account and no API key.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

NAME = "web_search"

# What the model reads to decide whether to search (Ollama's "tools" format).
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": "Search the internet for current or unfamiliar facts: news, prices, scores, releases.",
    "parameters": {"type": "object", "required": ["query"], "properties": {
        "query": {"type": "string", "description": "What to search for, in 2 to 8 words"}}}}}

# Search engines to try, in order. The second is only asked if the first fails.
ENGINES = {"text": ("duckduckgo", "yahoo"), "news": ("duckduckgo", "yahoo")}

MAX_QUERY = 200        # characters; a real search is far shorter
MAX_SUMMARY = 300      # characters kept per result; more text means a slower answer on a CPU

# ---------------------------------------------------------------- recognising a spoken request

START = r"^(?:(?:hey |ok |okay )?jarvis,? )?(?:please,? |(?:can|could|will|would) you (?:please )?)?"

# "search the web for ...", "google ...", "look up ..."
ASK = re.compile(
    START + r"(?:(?:do a )?(?:web |internet |online )?search (?:(?:the )?(?:web|internet|net)|online|google)(?: for| about)?"
    r"|(?:do a )?(?:web|internet|online) search (?:for|about|on)"
    r"|(?:look|check) (?:online|on the (?:web|internet)|the (?:web|internet))(?: for| about)?"
    r"|search for|look up|google(?! (?:chrome|maps|docs|drive|calendar)\b))[,:]?\s+(?P<query>.+)$", re.I | re.S)

# "look up the dentist in my notes" is about this PC, not the web
LOCAL = re.compile(r"\b(?:in|on|from) (?:my|your|the|this) (?:notes?|memory|memories|files?|folders?|"
                   r"calendar|email|inbox|brief(?:ing)?|pc|computer|laptop)\b", re.I)

NEWS = re.compile(r"\b(?:news|headlines?)\b", re.I)


# "look up prices, then ask Claude to write a plan": only the first part is the search
NEXT_STEP = re.compile(r",? (?:and )?then (?:ask|tell|have|get|use|hand|give|write|make|build|draft)\b.*$", re.I | re.S)


def query_from(text: str) -> str | None:
    """'Search the web for Mars news.' -> 'Mars news'. None if it isn't a search request."""
    m = ASK.match(text.strip())
    if not m or LOCAL.search(text):
        return None
    query = re.sub(r"\s+(?:online|on the (?:web|internet)|on google)$", "", NEXT_STEP.sub("", m["query"]).strip(" .!?"), flags=re.I)
    return query or None


# ---------------------------------------------------------------- talking to the search engine

def ddgs_search(kind: str, query: str, count: int, engine: str) -> list[dict]:
    """One search with one engine. This is the only function that uses the internet."""
    from ddgs import DDGS
    with DDGS(timeout=10) as search:
        return getattr(search, kind)(query, max_results=count, backend=engine)


def website(url: str) -> str:
    """'https://www.nasa.gov/mars/1' -> 'nasa.gov'"""
    return (urlparse(url).hostname or "unknown site").removeprefix("www.")


def tidy(text, limit: int) -> str:
    """One line of plain text, cut at a word if it's too long."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "..."


class WebSearch:
    def __init__(self, max_results: int = 3, search=ddgs_search, show=print):
        # When searching is allowed: "anytime" (the model may decide to), "asked" (only when
        # the user says so outright, like "search the web for ..."), or "never".
        self.mode = "anytime"
        self.max_results = max_results
        self.search = search        # swappable so tests don't use the internet
        self.show = show

    @property
    def tool(self) -> dict | None:
        """The model is only offered the tool if it may search without being asked."""
        return TOOL if self.mode == "anytime" else None

    @property
    def instructions(self) -> str:
        if self.mode == "never":
            return ""
        name = "INSTRUCTIONS.md" if self.mode == "anytime" else "INSTRUCTIONS_ASKED.md"
        return (Path(__file__).parent / name).read_text(encoding="utf-8").strip()

    def match(self, text: str) -> dict | None:
        """The details for run() if this is clearly a search request, else None."""
        query = query_from(text) if self.mode != "never" else None
        return {"query": query} if query else None

    def run(self, query: str = "") -> str:
        """Search, and return the results as text for the model to read."""
        query = tidy(query, MAX_QUERY)
        if not query:
            return "No search was done, because there were no search words."
        self.show(f"  (searching the web for: {query})")
        kinds = ["news", "text"] if NEWS.search(query) else ["text"]
        for kind in kinds:
            for engine in ENGINES[kind]:
                try:
                    results = self.search(kind, query, self.max_results, engine)
                except Exception as e:      # offline, blocked, or the engine changed its page: try the next
                    self.show(f"  ({engine} {kind} search didn't work: {tidy(e, 120)})")
                    continue
                if results:
                    return self.as_text(query, results)
        return (f"The web search for '{query}' found nothing. The internet may be down or the search engine "
                "may be refusing requests. Tell the user the search didn't work, and do not guess the answer.")

    def as_text(self, query: str, results: list[dict]) -> str:
        lines = [f"Web search results for '{query}':"]
        for i, r in enumerate(results[:self.max_results], start=1):
            # news results call the link "url" and have a date; ordinary ones call it "href"
            site = website(r.get("href") or r.get("url") or "")
            date = f", {str(r['date'])[:10]}" if r.get("date") else ""
            lines.append(f"{i}. {tidy(r.get('title'), 120)} ({site}{date}): {tidy(r.get('body'), MAX_SUMMARY)}")
        return "\n".join(lines)


def create(settings: dict) -> WebSearch:
    """Jarvis calls this once at the start. Raises ImportError if ddgs isn't installed."""
    import ddgs  # noqa: F401  (only checking that it's there)
    return WebSearch(max_results=settings.get("max_results", 3))

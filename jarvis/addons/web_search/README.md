# Web search

Lets Jarvis look things up on the internet. Free: no account and no API key.

## Set it up (once)

    uv pip install --python %USERPROFILE%\.venvs\jarvis\Scripts\python.exe -r jarvis\addons\web_search\requirements.txt

If the package isn't installed, Jarvis says web search is off and everything else still works.

## Use it

- Say it outright: "search the web for the Artemis launch date", "look up ...", "google ...".
  This is the quickest and most reliable way.
- Or just ask: "who won the game last night?" The AI model decides whether to search.

## What leaves the PC

Only the search words, which are printed on screen each time. They go to DuckDuckGo, or to
Yahoo if that fails. The AI model, your voice, your notes and the
conversation stay on the PC. When the model picks the search words itself, it is told to leave out
private details, but that is an instruction and not a guarantee, so check the printed line.

## Turn it off

In `settings.json`, set `"web_search": {"enabled": false}` under `"addons"`.

The setup interview can also limit it: "only when you ask" means Jarvis searches only after a request like
"search the web for ...", and "never" stops all searches. In the code this is `mode` in `web_search.py`.

## Files

| File | Job |
|---|---|
| `web_search.py` | The tool: spots requests, searches, tidies the results |
| `INSTRUCTIONS.md` | Added to the model's instructions. Edit it to change when Jarvis searches |
| `INSTRUCTIONS_ASKED.md` | Used instead when searches are only allowed on request |
| `requirements.txt` | The one package it needs, `ddgs` |
| `tests/` | Tests that use pretend results, so they work offline |

Nothing here imports the rest of Jarvis. To reuse it elsewhere, copy this folder.

## Known limits

- It reads the short summaries on the results page, not the pages themselves, so some answers aren't
  there. Weather and live scores are often missing.
- `ddgs` reads ordinary search pages and isn't an official service. Searches can be refused for a
  while after many in a row, or stop working until `ddgs` is updated.

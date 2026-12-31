"""
ADD-ONS: extra tools, each in its own folder.

    jarvis/addons/
        web_search/          one tool: its code, instructions, tests and package list
        setup_interview/     the questions Jarvis asks the first time he opens

An add-on doesn't import the rest of Jarvis or any other add-on, so a folder can be
moved to another project, or deleted, without breaking anything else.

To add one:
  1. Make a folder here. Its __init__.py must offer create(settings), returning an
     object with:
        tool            the description the model reads (Ollama's "tools" format),
                        or None if the model shouldn't start it by itself
        instructions    text added to the model's instructions while the add-on is on
        match(text)     details for run() if this is clearly a request for the tool,
                        or None to let the model decide
        run(**details)  do the job and return text for the model to read
     It can also have:
        asks_first      True if run() only asks permission ("Shall I send it?"). Jarvis says
                        run()'s text word for word, and the tool stays available after a web search
        answer(text)    called first with everything you say. Return what Jarvis should say,
                        or None if it isn't for this add-on. This is where a "yes" is handled,
                        so the model can never approve anything itself
        opening()       what to say when Jarvis starts, or "" for nothing
        listening       True to hear the reply in hands-free mode without another "Hey Jarvis"
  2. Turn it on in settings.json under "addons":  "my_tool": {"enabled": true}

Only add-ons named in settings.json are loaded. A folder that just appears here does nothing.
"""
from __future__ import annotations

import importlib


def load_addons(settings: dict) -> dict:
    """{tool name (or folder name, if it has no tool): add-on} for every add-on that's turned on and set up."""
    loaded = {}
    for name, options in settings.get("addons", {}).items():
        if not options.get("enabled", False):
            continue
        try:
            addon = importlib.import_module(f"{__name__}.{name}").create(options)
        except ImportError as e:
            print(f"({name} is off: {e}. See jarvis/addons/{name}/README.md)\n")
            continue
        loaded[addon.tool["function"]["name"] if addon.tool else name] = addon
    return loaded

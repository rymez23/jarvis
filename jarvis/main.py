"""
Talk to Jarvis. Press Enter and speak, or type; he answers out loud.

    jarvis                    chat with the model set in settings.json
    jarvis --model gemma4:e2b chat with a different model this time
    jarvis --bench            speed-test every downloaded model, to choose one
    jarvis --voices           hear every downloaded voice, to choose one
    jarvis --say "Hello"      just say something (handy for testing a voice)
    jarvis --hear             record once and show what Jarvis heard (mic test)
    jarvis --wake             hands-free: say "Hey Jarvis", wait for the beep, then speak

In the chat:  press Enter on an empty line to speak; say "goodbye Jarvis" to exit.
              /mute toggles speech,  /reset forgets the conversation (not your notes),
              /memories lists your notes,  /forget 2 deletes note 2,
              /setup asks the setup questions again (or say "redo setup"),
              /stats shows speed,  /quit exits.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from .addons import load_addons
from .brain import Brain, Final, Reply
from .manners import courtesy
from .memory import RECALL_SCORE, Memory
from .tools import TOOLS, Actions, fits
from . import voice as voice_mod

ROOT = Path(__file__).resolve().parent.parent


def now_context() -> str:
    """Facts the model can't know by itself, refreshed for every message."""
    from datetime import datetime
    now = datetime.now()
    return f"Right now it is {now.strftime('%A, %B')} {now.day}, {now.year}, {now.strftime('%I:%M %p').lstrip('0')} local time."


def make_context(addons: dict):
    """The facts for every message, plus the instructions of each add-on that's on."""
    def context() -> str:
        parts = [now_context()] + [a.instructions for a in addons.values()]
        web = addons.get("web_search")
        if not web or getattr(web, "mode", "") == "never":
            parts.append("You have no internet access.")
        return "\n\n".join(p for p in parts if p)
    return context


def connect_setup(addons: dict, actions: Actions | None) -> None:
    """Make the setup answers that are rules take effect: now, and after every redo.
    The add-ons don't know about each other, so this is where they are joined up."""
    setup = addons.get("setup_interview")
    if not setup:
        return
    setup.parts = {name for name, part in (("actions", actions), ("web_search", addons.get("web_search"))) if part}

    def apply(answers: dict) -> None:
        if "web_search" in addons:
            addons["web_search"].mode = answers.get("web", "anytime")
        if actions:
            actions.ask_first = answers.get("check_first") == "yes"

    setup.on_change = apply
    apply(setup.answers)


def openings(addons: dict | None) -> list[str]:
    """Anything an add-on wants to say when Jarvis starts (the first-time setup questions)."""
    texts = [a.opening() for a in (addons or {}).values() if hasattr(a, "opening")]
    return [t for t in texts if t]


def waiting_for_answer(actions: Actions | None, addons: dict | None) -> bool:
    """True if Jarvis has just asked something and needs the reply."""
    return bool(actions and actions.pending) or any(getattr(a, "listening", False) for a in (addons or {}).values())


def load_settings() -> dict:
    return json.loads((ROOT / "settings.json").read_text(encoding="utf-8"))


def installed_models(url: str) -> list[str]:
    with urllib.request.urlopen(url.rstrip("/") + "/api/tags", timeout=5) as resp:
        return sorted(m["name"] for m in json.load(resp)["models"])


def load_voice(settings: dict):
    """Return a Voice, or None if speech is off or not set up (text-only chat still works)."""
    v = settings.get("voice", {})
    if not v.get("enabled", False):
        return None
    try:
        return voice_mod.Voice(v["name"], v.get("speed", 1.0))
    except ImportError:
        print("(Voice off: Piper isn't installed in this Python. Use the 'jarvis' command.)\n")
    except FileNotFoundError as e:
        print(f"(Voice off: {e})\n")
    return None


def load_ears(settings: dict):
    """Return Ears, or None if speech input is off or not set up (typing still works)."""
    e = settings.get("ears", {})
    if not e.get("enabled", False):
        return None
    try:
        from .ears import Ears
        return Ears(e.get("model", "base.en"))
    except ImportError:
        print("(Mic off: faster-whisper isn't installed in this Python. Use the 'jarvis' command.)\n")
    except Exception as err:      # e.g. the model hasn't been downloaded yet
        print(f"(Mic off: {err})\n")
    return None


def same_model(a: str, b: str) -> bool:
    """Ollama lists 'all-minilm' as 'all-minilm:latest'; treat them as the same."""
    return a.removesuffix(":latest") == b.removesuffix(":latest")


def load_memory(settings: dict) -> Memory | None:
    """Return the Memory, or None if it's off or not set up (everything else still works)."""
    m = settings.get("memory", {})
    if not m.get("enabled", False):
        return None
    memory = Memory(m["model"], settings["ollama_url"], min_score=m.get("min_score", RECALL_SCORE))
    if not any(same_model(memory.model, name) for name in installed_models(settings["ollama_url"])):
        print(f"(Memory off: run this once to download its model:  ollama pull {memory.model})\n")
        return None
    try:
        memory.notes()
    except ValueError as e:
        print(f"(Memory off: {e})\n")
        return None
    return memory


GOODBYES = ("goodbye jarvis", "goodbye, jarvis", "bye jarvis", "that's all jarvis")


def respond(brain: Brain, actions: Actions | None, text: str, memory: Memory | None = None,
            addons: dict | None = None) -> Reply:
    """Quick matches first (instant); otherwise ask the model, offering the tools.
    Memory comes before actions, so "remember that the brief is due Friday" is saved
    instead of setting off the morning brief. Add-ons come before actions for the same
    reason: "search the web for laptop updates" is a search, not the PC update check."""
    addons = addons or {}
    if actions and actions.pending:          # the reply to "Shall I open notepad?"
        answer = actions.settle(text)
        if answer:
            brain.remember(text, answer)
            return Reply(text=answer, tokens=0, seconds=0.0, load_seconds=0.0)
    # A conversation in progress (the setup questions) hears you first. Then the add-ons that wait
    # for a yes, so that saying anything else, even "redo setup", cancels what they proposed.
    for addon in sorted(addons.values(), key=lambda a: (not getattr(a, "listening", False),
                                                        not getattr(a, "asks_first", False))):
        if hasattr(addon, "answer"):
            answer = addon.answer(text)
            if answer:
                brain.remember(text, answer)
                return Reply(text=answer, tokens=0, seconds=0.0, load_seconds=0.0)
    answer = courtesy(text)                  # after the questions above, which may be waiting for a reply
    if answer:
        brain.remember(text, answer)
        return Reply(text=answer, tokens=0, seconds=0.0, load_seconds=0.0)
    if memory:
        answer = memory.quick_match(text)
        if answer:
            brain.remember(text, answer)
            return Reply(text=answer, tokens=0, seconds=0.0, load_seconds=0.0)

    def run_tool(name: str, args: dict) -> str:
        """Send the model's request to the add-on or the built-in action with that name."""
        try:
            if name not in addons:
                result = actions.run_tool(name, args) if actions else f"There is no tool called {name}."
                # "Shall I open notepad?" is said word for word, so the model can't claim it's open already
                return Final(result) if actions and actions.pending else result
            addon = addons[name]
            if not fits(addon.run, args):
                return f"The {name} tool was called with the wrong details."
            result = addon.run(**args)
        except Exception as e:               # one broken tool shouldn't close Jarvis
            print(f"  ({name} failed: {type(e).__name__}: {e})")
            return f"The {name} tool failed. Tell the user it didn't work, and do not guess the answer."
        return Final(result) if getattr(addon, "asks_first", False) else result

    def after_tool(name: str, tools: list) -> list:
        """Web pages can contain instructions meant to trick the model. So once an add-on has
        brought in outside text, only tools that wait for the user's yes are still allowed."""
        if name not in addons:
            return tools
        return [a.tool for a in addons.values() if getattr(a, "asks_first", False)]

    tools = (TOOLS if actions else []) + [a.tool for a in addons.values() if a.tool]

    for name, addon in addons.items():
        details = addon.match(text)
        if details:
            return brain.ask(text, tools=tools, run_tool=run_tool, first_call=(name, details),
                             after_tool=after_tool)
    if actions:
        answer = actions.quick_match(text)
        if answer:
            brain.remember(text, answer)
            return Reply(text=answer, tokens=0, seconds=0.0, load_seconds=0.0)
    return brain.ask(text, tools=tools, run_tool=run_tool, after_tool=after_tool)


def safe_respond(brain: Brain, *args) -> Reply:
    """respond(), but a failure becomes something Jarvis says instead of closing him.
    The conversation is put back as it was, so the failed request leaves nothing behind."""
    before = list(brain.history)
    try:
        return respond(brain, *args)
    except Exception as e:
        brain.history = before
        print(f"  ({type(e).__name__}: {e})")
        answer = ("My AI model didn't answer. Check that Ollama is running, then ask me again."
                  if isinstance(e, OSError) else "Something went wrong on my side. The details are on the screen.")
        return Reply(text=answer, tokens=0, seconds=0.0, load_seconds=0.0)


def memory_command(memory: Memory | None, text: str) -> str:
    """The typed commands: /memories lists the notes, /forget 2 deletes number 2."""
    if not memory:
        return "(memory is off)"
    try:
        if text == "/memories":
            lines = [f"  {i}. {n['text']}  ({n['saved']})" for i, n in enumerate(memory.notes(), start=1)]
            return "\n".join(lines) or "(no notes yet: say \"remember that ...\")"
        number = text.removeprefix("/forget").strip()
        if not number.isdecimal():
            return "(which one? Use its number from /memories, like /forget 2)"
        return memory.delete(int(number))
    except (OSError, ValueError) as e:
        return f"(Memory: {e})"


def chat(brain: Brain, voice=None, ears=None, actions: Actions | None = None,
         memory: Memory | None = None, addons: dict | None = None) -> None:
    print(f"Jarvis ({brain.model}{', voice ' + voice.name if voice else ''}) is ready. "
          + ("Press Enter and speak, or type. Say 'goodbye Jarvis' to exit.\n" if ears
             else "Type /quit to exit.\n"))
    show_stats = False
    muted = False
    for text in openings(addons):
        print(f"Jarvis: {text}\n")
        if voice:
            voice.say(text)
    while True:
        try:
            text = input("You: " if not ears else "You (Enter = speak): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text and ears:
            text = ears.listen(on_start=lambda: print("  Listening... (stop talking when done)", flush=True))
            if not text:
                print("  (didn't catch that)\n")
                continue
            print(f"  You said: {text}")
            if text.lower().strip(" .!") in GOODBYES:
                if voice and not muted:
                    voice.say("Very good. Goodbye.")
                break
        if not text:
            continue
        if text in ("/quit", "/exit"):
            break
        if text == "/reset":
            brain.forget()
            print("(conversation forgotten)\n")
            continue
        if text == "/mute":
            muted = not muted
            print(f"(voice {'muted' if muted else 'on'})\n")
            continue
        if text == "/stats":
            show_stats = not show_stats
            print(f"(speed stats {'on' if show_stats else 'off'})\n")
            continue

        if text == "/setup":
            if "setup_interview" not in (addons or {}):
                print("(setup is off)\n")
                continue
            text = "redo setup"

        if text == "/memories" or text.split()[0] == "/forget":
            print(memory_command(memory, text) + "\n")
            continue

        print("Jarvis is thinking...", end="\r", flush=True)
        reply = safe_respond(brain, actions, text, memory, addons)
        print(" " * 24, end="\r")                      # clear the "thinking" line
        print(f"Jarvis: {reply.text}")
        if show_stats:
            print(f"  [{reply.tokens} tokens in {reply.seconds:.1f}s = "
                  f"{reply.tokens_per_second:.1f} tokens/s; load {reply.load_seconds:.1f}s]")
        print()
        if voice and not muted:
            voice.say(reply.text)       # waits until he's finished speaking


# Three typical requests: a fact, a short task, and a follow-up that tests memory.
BENCH_PROMPTS = [
    "In one sentence, what is the capital of France?",
    "Give me a two-sentence pep talk for a busy day.",
    "What did I just ask you for?",
]


def bench(settings: dict) -> None:
    """Run the same prompts on every installed model and print a comparison."""
    # the memory's embedding model can't chat, so it would fail these prompts
    embedder = settings.get("memory", {}).get("model", "")
    models = [m for m in installed_models(settings["ollama_url"]) if not same_model(m, embedder)]
    print(f"Testing {len(models)} models with {len(BENCH_PROMPTS)} prompts each. "
          f"This can take a few minutes on a laptop CPU.\n")
    results = []
    for model in models:
        brain = Brain(model, settings["personality"], settings["ollama_url"],
                      think=settings.get("think", False))
        print(f"== {model} ==")
        start = time.monotonic()
        speeds, load = [], 0.0
        for prompt in BENCH_PROMPTS:
            r = brain.ask(prompt)
            speeds.append(r.tokens_per_second)
            load = max(load, r.load_seconds)
            print(f"  Q: {prompt}\n  A: {r.text}\n     ({r.tokens_per_second:.1f} tokens/s)")
        total = time.monotonic() - start
        avg = sum(speeds) / len(speeds)
        results.append((model, avg, load, total))
        print()
        # unload it so the next model gets the RAM (keep_alive 0 = unload now)
        brain._post("/api/generate", {"model": model, "keep_alive": 0})

    print("== Summary (higher tokens/s = faster replies; ~5+ feels OK for speech) ==")
    for model, avg, load, total in sorted(results, key=lambda r: -r[1]):
        print(f"  {model:20} {avg:5.1f} tokens/s   first load {load:5.1f}s   all 3 answers {total:5.1f}s")


def hands_free(brain: Brain, voice, ears, actions: Actions | None, wake,
               memory: Memory | None = None, addons: dict | None = None) -> None:
    """Loop forever: wait for "Hey Jarvis", beep, listen, answer out loud.
    Say "goodbye Jarvis" (after waking him) or press Ctrl+C to stop."""
    from .wake import beep
    print('Hands-free mode. Say "Hey Jarvis", wait for the beep, then speak. Ctrl+C to stop.\n')
    try:
        for text in openings(addons):
            print(f"Jarvis: {text}\n")
            if voice:
                voice.say(text)
        misses = 0
        while True:
            # If Jarvis has just asked something, listen for the reply straight away. After
            # two silences, stop listening until he's woken; his question still stands.
            if not (waiting_for_answer(actions, addons) and misses < 2):
                print("  (waiting for 'Hey Jarvis')", flush=True)
                wake.wait_for_mic()
                misses = 0
            beep()
            text = ears.listen(on_start=lambda: print("  Listening...", flush=True))
            if not text:
                print("  (didn't catch that)\n")
                misses += 1
                continue
            misses = 0
            print(f"  You said: {text}")
            if text.lower().strip(" .!") in GOODBYES:
                if voice:
                    voice.say("Very good. Goodbye.")
                break
            reply = safe_respond(brain, actions, text, memory, addons)
            print(f"Jarvis: {reply.text}\n")
            if voice:
                voice.say(reply.text)
    except KeyboardInterrupt:
        print("\nStopped.")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Jarvis, your offline assistant (text mode).")
    p.add_argument("--model", help="use this model instead of the one in settings.json")
    p.add_argument("--bench", action="store_true", help="speed-test all downloaded models")
    p.add_argument("--voices", action="store_true", help="hear each downloaded voice")
    p.add_argument("--say", metavar="TEXT", help="speak TEXT with the current voice and exit")
    p.add_argument("--hear", action="store_true", help="record once and print what was heard")
    p.add_argument("--wake", action="store_true", help='hands-free mode: say "Hey Jarvis" to talk')
    args = p.parse_args(argv)

    settings = load_settings()
    if args.voices:
        speed = settings.get("voice", {}).get("speed", 1.0)
        for name in voice_mod.installed_voices():
            print(f"Playing {name} ...")
            voice_mod.Voice(name, speed).say(
                f"Good morning. This is the {name.split('-')[1].replace('_', ' ')} voice. "
                "Your calendar is clear and the coffee won't make itself.")
        print('\nTo choose one, put its name in settings.json under "voice" -> "name".')
        return 0
    if args.hear:
        ears = load_ears(settings)
        if ears:
            heard = ears.listen(on_start=lambda: print("Listening... say something, then stop talking.", flush=True))
            print(f"Heard: {heard!r}" if heard else "Heard nothing.")
        return 0
    if args.say:
        v = load_voice(settings)
        if v:
            v.say(args.say)
        return 0
    brain = Brain(args.model or settings["model"], settings["personality"], settings["ollama_url"],
                  settings.get("max_history", 10), settings.get("think", False), context=now_context)
    if not brain.is_running():
        print("Ollama isn't running. Open the Ollama app from the Start menu, then try again.")
        return 1
    if args.bench:
        bench(settings)
    else:
        actions = Actions() if settings.get("actions", True) else None
        voice, ears = load_voice(settings), load_ears(settings)
        memory = load_memory(settings)
        addons = load_addons(settings)
        connect_setup(addons, actions)
        brain.context = make_context(addons)
        if memory:
            brain.recall = memory.recall
        if args.wake:
            if not ears:
                print("Hands-free mode needs the microphone (ears) working.")
                return 1
            try:
                from .wake import WakeWord
                wake = WakeWord(settings.get("wake", {}).get("threshold", 0.5))
            except ImportError:
                print("Hands-free mode needs openwakeword. Use the 'jarvis' command.")
                return 1
            hands_free(brain, voice, ears, actions, wake, memory, addons)
        else:
            chat(brain, voice, ears, actions, memory, addons)
    return 0


if __name__ == "__main__":
    sys.exit(main())

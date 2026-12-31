# Jarvis

An offline, voice-driven assistant for a CPU-only laptop, built one part at a time.
The AI, speech and notes all run on this PC. Only two optional add-ons use the internet: web search,
which sends just the search words, and Claude hand-offs, which send a job only after you say yes.

## Commands

    jarvis                     chat by typing (stage 1)
    jarvis --model gemma4:e2b  use a different downloaded model this time
    jarvis --bench             speed-test every downloaded model
    jarvis --voices            hear every downloaded voice
    jarvis --say "Hello"       speak a line with the current voice
    jarvis --hear              mic test: record once and show what was heard
    jarvis --wake              hands-free: say "Hey Jarvis", wait for the beep, then speak

In chat: press **Enter on an empty line and speak** (it stops when you go quiet), or type.
Say "goodbye Jarvis" to exit. `/mute` toggles speech, `/stats` shows speed, `/reset` forgets the conversation (not your notes),
`/memories` lists your notes, `/forget 2` deletes note 2, `/setup` asks the setup questions again, `/quit` exits.

## Things Jarvis can do

| Say something like | What happens |
|---|---|
| "Thank you" / "Good job" / "Hello" / "Good night" | Answers politely, straight away (`jarvis/manners.py`) |
| "What time is it?" / "What's the date?" | Tells you |
| "Open VS Code" / "Launch the browser" | Opens it (only apps on the list in `jarvis/tools.py`) |
| "Read me my morning brief" | Reads today's calendar, email, PC updates and top headlines |
| "Any updates on my computer?" | Says what needs updating, from the morning brief |
| "Redo setup" / "What's my setup?" | Asks the setup questions again, or reads your answers |
| "Remember that my locker number is 42" | Saves a note that lasts after he closes |
| "Which locker is mine?" | Finds the note by meaning and uses it to answer |
| "What do you remember?" | Reads your newest notes |
| "Ask Claude to compare three pricing plans" | Shows the job, waits for your yes, then saves and sums up the answer |
| "Ask Claude to make a landing page" | After your yes, Claude writes the code in a new folder |
| "Ask Claude to fix the bug in my app" | After your yes, Claude changes your project. You can undo it with git |
| "How many tokens has Claude used?" | Sums up this month's hand-offs |
| "Forget what I told you about my locker" | Deletes the closest matching note and says which |

Common phrasings are matched instantly in code; anything else goes to the model,
which can choose an action itself ("tool calling"), up to three rounds per request. To add an action, see the top
of `jarvis/tools.py`.

## Add-ons

Extra tools live in their own folders under `jarvis/addons`, each with its own code, instructions,
tests and package list, so one can be moved or removed without touching the rest. The top of
`jarvis/addons/__init__.py` explains how to add one.

- [Setup interview](jarvis/addons/setup_interview/README.md): a few questions the first time Jarvis opens, so
  he knows what you want him for. Say "redo setup" to change the answers. They stay on this PC.
- [Web search](jarvis/addons/web_search/README.md): looks things up online. Only the search words are
  sent. Needs one install, and can be turned off.
- [Claude Code](jarvis/addons/claude_code/README.md): hands big jobs, including coding, to a stronger AI. Jarvis shows the
  job and waits for your yes. Needs Claude Code and a paid Claude plan, and can be turned off.

## Memory

Needs one download (about 46 MB), then works offline:

    ollama pull all-minilm

This is [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2), a small
open model from Hugging Face that turns a sentence into 384 numbers describing its meaning. Jarvis
compares your question's numbers with each note's and gives the closest notes to the main model.
The top of `jarvis/memory.py` explains it step by step.

Only things you ask him to remember are saved. Notes are plain, unencrypted text on this PC, so
don't store passwords in them.

## Settings (settings.json)

- `model`: which model to use (see `ollama list`)
- `personality`: the instructions Jarvis always follows
- `max_history`: how many recent messages it remembers (fewer = faster)
- `think`: let "thinking" models reason first (smarter, much slower on CPU)
- `voice`: `name` (a downloaded Piper voice), `speed` (1.0 normal, 0.9 faster), `enabled`
- `ears`: `model` (Whisper model; `base.en` is downloaded), `enabled`
- `actions`: `true` lets Jarvis use the actions above
- `addons`: extra tools; `enabled` turns each one on or off
- `wake`: `threshold` for "Hey Jarvis" (0.3 wakes easily, 0.7 needs a clear call)
- `memory`: `model` (the embedding model), `min_score` (how closely a note must match; lower = more notes used), `enabled`

## Where things live

| What | Where |
|---|---|
| Code (this folder) | `Projects\jarvis` (C:\Users\<you>\Projects, outside OneDrive) |
| Python 3.13 environment (Piper etc.) | `C:\Users\<you>\.venvs\jarvis` (not synced) |
| Voices | `C:\Users\<you>\.jarvis\voices` |
| Speech-to-text model | `C:\Users\<you>\.jarvis\whisper` |
| AI models | `C:\Users\<you>\.ollama\models` (managed by Ollama) |
| Your notes | `C:\Users\<you>\.jarvis\memory\notes.json` |
| Your setup answers | `C:\Users\<you>\.jarvis\setup\answers.json` |

The `jarvis` command uses the Python 3.13 environment. To add a package to it:

    uv pip install --python %USERPROFILE%\.venvs\jarvis\Scripts\python.exe <package>

## Build plan

1. Brain: Ollama + text chat. **Done.**
2. Voice out: Piper text-to-speech. **Done.**
3. Voice in: push-to-talk with faster-whisper. **Done.**
4. Actions: time, open apps, read the morning brief aloud. **Done.**
5. Wake word: "Hey Jarvis" with openWakeWord. **Done.**
6. Memory: notes that last between sessions, found by meaning. **Done.**

Stages 2+ need Python 3.13 in a virtual environment (voice libraries lag behind 3.15).

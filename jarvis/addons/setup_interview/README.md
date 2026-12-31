# Setup interview

Jarvis asks a few questions the first time he opens, so he knows what he'll be used for. Nothing to
install.

## Use it

- **First time:** it starts by itself.
- **Again, whenever you like:** say "redo setup" (or "let's redo setup", "set up again"), or type `/setup`.
  He tells you each current answer first; say "keep" to leave it.
- **See your answers:** "what's my setup?"

During the questions: "skip", "keep" or (for the first three) "no thanks" moves on, "go back" returns
to the last question, "clear" removes an answer, "repeat" asks again, and "stop" ends early and keeps what you've said so far. In hands-free
mode you don't need "Hey Jarvis" between questions, only the beep. Keep spoken answers to a sentence:
he takes a one second pause as the end.

## What each answer changes

| Question | What it does |
|---|---|
| What should I call you? | The model is told your name |
| What do you mainly want me for? | The model is told, so it can fit its answers to it |
| What are you working towards? | The same |
| Short or detailed answers? | The model is told which |
| When may I search the web? | **Enforced in code.** Any time, only when you ask outright, or never |
| Check before opening an app? | **Enforced in code.** With yes, he asks "Shall I open notepad?" and waits for a yes |

The first four guide a small AI model, which doesn't always follow them. The last two are rules it can't
get past. Skipped questions leave Jarvis as he was before: searching any time, and opening apps straight away.
The web rule covers Jarvis's own searches. Jobs for Claude always wait for your yes.

## Privacy

Answers are saved as plain text on this PC, in `C:\Users\<you>\.jarvis\setup\answers.json`, not in this
folder. The model is told to keep them out of web searches, but that is an instruction and not a
guarantee. Each search is printed on screen. Delete the file to start over.

## Turn it off

In `settings.json`, set `"setup_interview": {"enabled": false}` under `"addons"`. That also stops the
answers from being used, including the web and check-first rules.

## Files

| File | Job |
|---|---|
| `setup_interview.py` | The questions, the interview, and how the answers are used |
| `tests/` | Tests, which run without the AI model |

Nothing here imports the rest of Jarvis. `connect_setup` in `jarvis/main.py` passes the two rules on.

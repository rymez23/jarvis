# Claude Code hand-offs

Lets Jarvis give a big job to Claude, a stronger AI, and bring back the answer.

## Set it up (once)

You need a paid Claude plan. The free plan doesn't include Claude Code. In PowerShell:

    irm https://claude.ai/install.ps1 | iex

Open a new terminal, run `claude`, and sign in with your Claude account. If Claude Code isn't
installed, Jarvis says this add-on is off and everything else still works.

## Use it

1. Say or type "ask Claude to ...", "have Claude ..." or "hand this to Claude: ...". This is the most
   reliable way. For other big requests, Jarvis may suggest it himself.
2. He shows the exact job and asks "Shall I send it?"
3. Say **yes**. In hands-free mode, say "Hey Jarvis" first. Anything other than a plain yes drops the job.
4. Wait. Jarvis can't do anything else until it's finished. Ctrl+C stops the job.
5. He reads out a short version. The full answer is on the screen and saved.

## Coding

| Say "ask Claude to ..." | What happens |
|---|---|
| "make a landing page for a bakery" | Claude writes it in a new folder under `Projects\jarvis-builds` |
| "make the header blue on the website you made" | Claude changes the last thing it built |
| "fix the login bug in my app" | Claude changes your project, the one named in `folder` |
| "explain my code" | Claude reads your project and changes nothing |

Name the thing you mean ("my app", "the website you made"), because that's how Jarvis tells these
apart. His question always says what Claude could do and in which folder, so check it before you say yes.

**Undoing changes.** Your project has to be in git with everything committed, or Jarvis won't offer the
job. Afterwards he lists the changed files and shows two commands: one to see the changes, and one to
undo them all. The undo keeps a copy, so `git stash pop` brings the changes back. For things Claude
built, Jarvis makes the git commits himself. He never commits to your own project.

**Claude doesn't run its code.** It can't start programs, so its code is untested until you try it. Look
through it first, as with any code you didn't write.

## What Claude can and can't do

| Kind of job | Can | Can't |
|---|---|---|
| General | Search the web | See any files |
| Explain a project | Read files in that one folder | Change files, use the web |
| Change a project | Read, edit and add files in that one folder | Run anything, use the web |
| Build something new | Write files in its own new folder | See your other files, run anything, use the web |

It can't use your connected apps in any of these. It never gets the web and files together, because a
web page could trick an AI into sending your files somewhere. In your project it also can't open `.env`
files, anything your `.gitignore` lists, or git's own folder. Claude does receive the contents of the
other files it reads, so don't point `folder` at anything with passwords in it.

## What it costs

Jobs use your Claude plan's normal limits. Jarvis hides any API keys from Claude Code and won't send a
job unless it's signed in with a Claude plan. If you have turned on paid extra usage in your Claude
account, going past your plan's limits can still cost money, so turn that off if you want a firm $0.

## How it saves tokens

Tokens are how AIs measure work, and what paid AIs charge for. `token_saver.py` explains each step:

1. Jarvis's own model does the easy work, which uses none of Claude's tokens.
2. The same general job within 7 days gets the saved answer. Say "ask Claude **again** to ..." for a fresh
   one. Coding jobs are always fresh, because the files may have changed.
3. Claude gets only the job, not your conversation or notes.
4. Claude is told to be brief, and the mid-priced Sonnet model does the work.
5. Each job and each day has a size limit. When the day's allowance is used up, nothing more is sent.

Sizes are in dollars of "API value": what the work would cost at pay-per-use prices. It's a ruler,
not a bill. The limits can be passed slightly, because Claude Code checks its estimate as it goes.

Ask "how many tokens has Claude used?" for this month's total.

## Records

Everything is in `C:\Users\<you>\.jarvis\handoffs\`, as plain text:

- One file per finished job, with the job and the full answer.
- `log.jsonl`, with one line when a job starts and one when it ends. `api_value_usd` is what the job
  would cost at API prices. It's an estimate of size, not a charge.

## Settings (settings.json, under "addons" -> "claude_code")

- `enabled`: false turns it off
- `folder`: the one project Claude may read and change, like `~/Projects/my-app`. Empty means none
- `builds`: where new projects go (`~/Projects/jarvis-builds`)
- `daily_limit`: the most jobs started per day (5)
- `timeout_minutes`: when to give up on a job (20)
- `model`: `haiku` (lightest), `sonnet` or `opus` (strongest)
- `job_size`, `daily_size`: the biggest job, and the most per day, in API value (0.5 and 1.5)
- `reuse_days`: how long a saved answer is reused (7). 0 turns that off

## Files

| File | Job |
|---|---|
| `claude_code.py` | The tool: spots requests, asks first, starts Claude Code, saves the answer |
| `coding.py` | Coding jobs: which folder, what Claude may do there, and how to undo it |
| `token_saver.py` | Saved answers, size limits and the monthly report |
| `INSTRUCTIONS.md` | Added to the model's instructions. Edit it to change when Jarvis suggests a hand-off |
| `tests/` | Tests with a pretend Claude Code, so nothing is sent |

Nothing here imports the rest of Jarvis. To reuse it elsewhere, copy this folder.

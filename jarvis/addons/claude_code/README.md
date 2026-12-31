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

## What Claude can and can't do

| | A general job | A job about your project |
|---|---|---|
| When | Any time | Only if `folder` is set and the job mentions your code, project or files |
| Can | Search the web | Read files in that one folder |
| Can't | See your files | Use the web |

It can't change files, run commands or use your connected apps in either case. It never gets the web
and your files together, because a web page could trick an AI into sending your files somewhere.
Claude does receive the contents of the files it reads, so don't point `folder` at anything with
passwords in it.

## What it costs

Jobs use your Claude plan's normal limits. Jarvis hides any API keys from Claude Code and won't send a
job unless it's signed in with a Claude plan. If you have turned on paid extra usage in your Claude
account, going past your plan's limits can still cost money, so turn that off if you want a firm $0.

## How it saves tokens

Tokens are how AIs measure work, and what paid AIs charge for. `token_saver.py` explains each step:

1. Jarvis's own model does the easy work, which uses none of Claude's tokens.
2. The same general job within 7 days gets the saved answer. Say "ask Claude **again** to ..." for a fresh
   one. Project jobs are always fresh, because your files may have changed.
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
- `folder`: the one folder Claude may read, like `~/Projects/my-app`. Empty means none
- `daily_limit`: the most jobs started per day (5)
- `timeout_minutes`: when to give up on a job (10)
- `model`: `haiku` (lightest), `sonnet` or `opus` (strongest)
- `job_size`, `daily_size`: the biggest job, and the most per day, in API value (0.5 and 1.5)
- `reuse_days`: how long a saved answer is reused (7). 0 turns that off

## Files

| File | Job |
|---|---|
| `claude_code.py` | The tool: spots requests, asks first, starts Claude Code, saves the answer |
| `token_saver.py` | Saved answers, size limits and the monthly report |
| `INSTRUCTIONS.md` | Added to the model's instructions. Edit it to change when Jarvis suggests a hand-off |
| `tests/` | Tests with a pretend Claude Code, so nothing is sent |

Nothing here imports the rest of Jarvis. To reuse it elsewhere, copy this folder.

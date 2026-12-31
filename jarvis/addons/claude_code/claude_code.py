"""
CLAUDE CODE: lets Jarvis hand a big job to a stronger AI.

Jarvis's own model is small, so it's quick and private but weak at long or difficult
work. Claude Code is a program from Anthropic that can be started by another program.
This is what happens:

  1. You say "ask Claude to ..." (or the model decides a job is too big for it).
  2. Jarvis shows the exact task and asks "Shall I send it?" Nothing has left the PC yet.
  3. You say yes. Only then is Claude Code started, with the task and nothing else.
  4. The full answer is saved as a file. Jarvis reads out the short version.
  5. A line is added to the log, so there's a record of every job.

Everything the add-on needs is in this folder, and nothing here imports the rest
of Jarvis, so the folder can be copied into another project as it is.

SAFETY
  - Your "yes" is checked here in code. The model can propose a job but can't approve one.
  - Claude can write code, but only in one folder per job, and the question says which.
    It gets no tool that runs commands, so it can't start what it wrote. coding.py picks the
    folder and makes sure changes to your project can be undone.
  - It gets EITHER the web OR one folder, never both. A web page could contain
    instructions meant to trick an AI into giving your files away. An AI that can
    read your files has no web tool here to send them with.
  - It only uses a Claude subscription sign-in. An API key, which costs money per
    request, is hidden from Claude Code, so a forgotten key can't run up a bill.

Keeping jobs small is explained in token_saver.py.

Uses only Python's standard library.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from . import coding, token_saver

NAME = "hand_off"

# What the model reads to decide whether to hand off (Ollama's "tools" format).
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": "Give a hard or long job to Claude, a stronger AI. For writing or fixing code, building "
                   "websites and apps, reports, plans, comparisons and in-depth research. "
                   "Not for small talk or simple facts.",
    "parameters": {"type": "object", "required": ["task"], "properties": {
        "task": {"type": "string", "description": "The complete job, written so it makes sense on its own"}}}}}

HANDOFF_DIR = Path.home() / ".jarvis" / "handoffs"
BUILDS_DIR = Path.home() / "Projects" / "jarvis-builds"      # each new coding job gets a folder in here
ANSWER = "\n\n# Claude's answer\n\n"      # the heading between the job and the answer in a saved file
MAX_TASK = 4000            # characters; longer tasks are refused, never quietly shortened
YES_SECONDS = 300          # a "yes" after 5 minutes is probably about something else

# Variables that would make Claude Code use something other than your subscription.
PAID = re.compile(r"^(?:ANTHROPIC_|CLAUDE_CODE_USE_|CLAUDE_CODE_OAUTH_TOKEN$)")

STYLE = ("Your answer goes to a voice assistant. Start with a plain summary of one or two short sentences, "
         "with no Markdown, because it is read aloud. Then leave a blank line and give the full answer. "
         "Be brief: under 600 words unless the job asks for a longer piece. Don't repeat the job back. "
         "Nobody can answer questions, so make sensible assumptions and say what they are.")

# ---------------------------------------------------------------- recognising what was said

START = r"^(?:(?:hey |ok |okay )?jarvis,? )?(?:please,? |(?:can|could|will|would) you (?:please )?)?"

# "ask Claude to ...", "have Claude ...", "hand this to Claude: ..."
# Adding "again" skips the saved answer: "ask Claude again to ..."
# Speech-to-text often writes "Claude" as "Cloud" or "Clawed". Those only count in
# "ask cloud to ...", so "use cloud storage" isn't mistaken for a job.
ASK = re.compile(
    START + r"(?:(?:ask|tell|have|get|use) claude(?: code)?(?P<again1> again)?(?:,? (?:to|about|for))?"
    r"|(?:ask|tell|have|get) (?:cloud|clawed|clod)(?: code)?(?P<again2> again)? (?:to|about)"
    r"|(?:hand|give|send) (?:this |that |it )?(?:off |over )?to (?:claude|cloud|clawed|clod)(?: code)?)"
    r"[,:]?\s+(?P<task>.+)$", re.I | re.S)

# The whole reply has to be a yes. "Yes, but change the ending" is not one.
# Nor is "okay, thanks": people also say it to end a conversation.
YES = re.compile(r"^(?!ok(?:ay)? thank)(?:yes|yeah|yep|yup|sure|ok|okay|go ahead|do it|send it|please do)"
                 r"(?: (?:please|thanks|thank you|go ahead|do it|send it|jarvis|sir))*$")
NO = re.compile(r"^(?:no|nope|nah|cancel|stop|never ?mind|don't|do not)\b")


def plain(text: str) -> str:
    """'Yes, please!' -> 'yes please'"""
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ]", " ", text.lower().replace("\u2019", "'"))).strip()


# ---------------------------------------------------------------- starting Claude Code

def find_claude() -> str | None:
    """Where the program is. The installer's folder is checked too, in case it isn't on the PATH."""
    installed = Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
    return shutil.which("claude") or (str(installed) if installed.exists() else None)


def safe_env(env=None) -> dict:
    """The environment for Claude Code, without API keys or other paid ways to connect."""
    return {k: v for k, v in (os.environ if env is None else env).items() if not PAID.match(k.upper())}


def command(program: str, kind: str, max_turns: int, model: str, size: float, rules: Path | None = None) -> list[str]:
    """The options that set what a job can do. The task isn't here: it's sent separately, as input."""
    tools = coding.TOOLS[kind]
    return [program, "-p", "--output-format", "json",
            "--restricted",                       # no commands; file tools can't leave the folder
            f"--tools={tools}", f"--allowedTools={tools}",
            "--strict-mcp-config", "--disallowedTools=mcp__*",       # none of your connected apps
            "--permission-mode", "dontAsk", "--permission-prompts", "none",      # anything else: refused
            *(["--settings", str(rules)] if rules else []),          # files it can't open; see coding.py
            "--model", model, "--max-budget-usd", f"{size:.2f}",     # see token_saver.py
            "--max-turns", str(max_turns), "--no-session-persistence",
            "--append-system-prompt", STYLE + (coding.STYLE if kind in coding.WRITES else "")]


def run_program(args: list[str], cwd: str, text: str, timeout: float) -> str:
    """Run a program, give it `text`, and return what it printed. Claude Code is
    only ever started here. subprocess stops the program itself on a timeout or Ctrl+C."""
    done = subprocess.run(args, input=text, cwd=cwd, env=safe_env(), timeout=timeout,
                          capture_output=True, encoding="utf-8", errors="replace")
    return done.stdout or done.stderr


# ---------------------------------------------------------------- the add-on

class ClaudeCode:
    tool = TOOL
    asks_first = True         # tells Jarvis: say run()'s question word for word

    def __init__(self, program: str, folder: str = "", daily_limit: int = 5, timeout_minutes: float = 20,
                 max_turns: int = 40, model: str = "sonnet", job_cap: float = 0.5, daily_cap: float = 1.5,
                 reuse_days: float = 7, builds: str = "", save_to: Path | None = None, runner=run_program, show=print,
                 clock=datetime.now, timer=time.monotonic):
        self.program = program
        self.folder = Path(folder).expanduser() if folder else None
        self.builds = Path(builds or BUILDS_DIR).expanduser()
        self.daily_limit = daily_limit
        self.timeout = timeout_minutes * 60
        self.max_turns = max_turns
        self.model = model
        self.job_cap, self.daily_cap = job_cap, daily_cap      # sizes in API value; see token_saver.py
        self.reuse_days = reuse_days
        self.save_to = save_to or HANDOFF_DIR
        self.runner = runner          # swappable so tests don't start the real program
        self.show = show
        self.clock, self.timer = clock, timer
        self.waiting = None           # (task, kind, folder or None, when it was proposed)
        self.instructions = (Path(__file__).parent / "INSTRUCTIONS.md").read_text(encoding="utf-8").strip()

    # ------------------------------------------------------------ step 1: propose

    def match(self, text: str) -> dict | None:
        """The details for run() if this clearly asks for Claude, else None."""
        m = ASK.match(text.strip())
        if not m:
            return None
        return {"task": m["task"].strip(), **({"again": True} if m["again1"] or m["again2"] else {})}

    def run(self, task: str = "", again: bool = False) -> str:
        """Propose a job. Sends nothing: it returns the question to ask, or a saved answer."""
        self.waiting = None
        task = str(task).strip()
        if not task:
            return "What would you like me to ask Claude?"
        if len(task) > MAX_TASK:
            return f"That job is too long to hand over. The most I can send is {MAX_TASK} characters."
        lines = self.read_log()
        kind, folder = coding.plan(task, self.folder, coding.last_built(lines))
        if kind == "general" and not again:
            reply = self.saved_answer(lines, task)
            if reply:
                return reply
        if self.sent_today(lines) >= self.daily_limit:
            return f"I've reached today's limit of {self.daily_limit} jobs for Claude, so I haven't sent it."
        if not token_saver.budget(lines, self.clock(), self.job_cap, self.daily_cap):
            return "Claude's allowance for today is used up, so I haven't sent it."
        if kind == "build":
            folder = coding.new_folder(self.builds, task, self.clock())
        problem = self.folder_problem(kind, folder)
        if problem:
            return problem
        self.waiting = (task, kind, folder, self.timer())
        where = folder.name if folder else ""
        can = {"general": "search the web, but not see your files",
               "read": f"read the files in {where}, but not change them",
               "change": f"read and change the files in {where}, but not run them",
               "build": "write files in a new folder, but not run them or see your other files"}[kind]
        self.show(f"\n  Job for Claude: {task}\n  Claude can {can}.\n" + (f"  Folder: {folder}\n" if folder else "")
                  + "  This leaves your PC and uses your Claude plan's limits. Say yes to send it.\n")
        return f"I'd ask Claude: {task.rstrip(' .!?')}. Claude could {can}. Shall I send it?"

    def folder_problem(self, kind: str, folder: Path | None) -> str | None:
        """What to say if the job can't go ahead in this folder, else None."""
        if kind in ("general", "build"):
            return None
        if not folder:
            return ("I don't know which project you mean. Put its folder in my settings, under claude code, "
                    "or ask Claude to build something new.")
        if not folder.is_dir():
            return f"I can't find the project folder, {folder}. Check it in the settings."
        if kind == "change":
            if folder.parent == self.builds:
                coding.save_point(folder)
            return coding.cant_undo(folder)
        return None

    def saved_answer(self, lines: list[dict], task: str) -> str | None:
        """What to say if Claude did this job recently, else None."""
        old = token_saver.find_saved(lines, task, self.clock(), self.reuse_days)
        if not old:
            return None
        try:
            text = (self.save_to / Path(old["answer"]).name).read_text(encoding="utf-8").split(ANSWER, 1)[1].strip()
        except (OSError, IndexError):             # the file was deleted or changed: ask Claude after all
            return None
        self.log(task, "general", None, "reused", saved=Path(old["answer"]))
        self.show(f"\n{text}\n\n  (saved answer from {old['time'][:10]}, so no tokens were used)")
        return f"Claude already answered that. {summary(text)} Say ask Claude again, with the job, for a fresh answer."

    # ------------------------------------------------------------ step 2: your answer

    def answer(self, text: str) -> str | None:
        """Called with everything you say. Returns None unless it settles a proposed job."""
        if token_saver.USAGE.search(text):
            return token_saver.report(self.read_log(), self.clock())
        if not self.waiting:
            return None
        task, kind, folder, proposed = self.waiting
        self.waiting = None                       # one chance: anything but a yes drops the job
        said = plain(text)
        if self.timer() - proposed > YES_SECONDS:
            return "That offer has expired, so I haven't sent anything. Ask me again." if YES.match(said) else None
        if YES.match(said):
            return self.send(task, kind, folder)
        if NO.match(said):
            return "Very good. I haven't sent it."
        self.show("  (the job for Claude was not sent)")
        return None                               # something new: let Jarvis deal with it as usual

    # ------------------------------------------------------------ step 3: send

    def send(self, task: str, kind: str, folder: Path | None) -> str:
        """Start Claude Code, wait, save the answer, and return the short version to say."""
        problem = self.sign_in_problem() or self.folder_problem(kind, folder)      # checked again: time has passed
        if problem:
            return problem
        started = self.timer()
        size = token_saver.budget(self.read_log(), self.clock(), self.job_cap, self.daily_cap)
        if not size:
            return "Claude's allowance for today is used up, so I haven't sent it."
        if kind == "build":
            try:
                folder.mkdir(parents=True)
            except OSError as e:
                self.show(f"  (couldn't make {folder}: {e})")
                return "I couldn't make a folder for that, so I haven't sent anything."
        try:
            self.log(task, kind, folder, "started")     # before sending, so it counts even if Jarvis is closed
        except OSError as e:                      # no record means no daily limit, so don't send
            self.show(f"  (couldn't write the log: {e})")
            return "I couldn't write to my log, so I haven't sent anything."
        self.show("  (Claude is working on it. This can take a few minutes. Ctrl+C stops it.)")
        status, reply, saved, used = self.work(task, kind, folder, size)
        self.log(task, kind, folder, status, self.timer() - started, saved=saved, **used)
        if kind in coding.WRITES:
            reply += self.show_files(kind, folder, status)
        return reply

    def work(self, task: str, kind: str, folder: Path | None, size: float) -> tuple[str, str, Path | None, dict]:
        """Do the job. Returns its status for the log, what to say, the saved answer, and what it used."""
        try:
            # an empty folder to work in, so there's nothing of yours for it to see
            with tempfile.TemporaryDirectory() as empty:
                rules = None
                if folder:
                    rules = Path(empty) / "rules.json"
                    rules.write_text(coding.off_limits(folder), encoding="utf-8")
                raw = self.runner(command(self.program, kind, self.max_turns, self.model, size, rules),
                                  str(folder or empty), task, self.timeout)
        except subprocess.TimeoutExpired:
            return "timed out", "Claude took too long, so I stopped it.", None, {}
        except KeyboardInterrupt:
            return "stopped", "I've stopped that job.", None, {}
        except OSError as e:
            self.show(f"  (couldn't start Claude Code: {e})")
            return "failed", "I couldn't start Claude Code. The details are on the screen.", None, {}
        result = read_json(raw)
        text = str(result.get("result") or "").strip()
        used = {"value": result.get("total_cost_usd"), "tokens": token_saver.tokens(result.get("usage"))}
        if result.get("subtype") == "error_max_budget_usd":
            return ("failed", "That job was bigger than the size limit, so Claude stopped early. "
                    "Try a smaller piece of it.", None, used)
        if result.get("is_error") is not False or not text:
            self.show(f"  (Claude Code said: {text or result.get('subtype') or raw.strip()[:500] or 'nothing'})")
            return "failed", "Claude couldn't finish that job. The details are on the screen.", None, used
        try:
            saved = self.save(task, text)
        except OSError as e:                      # don't lose an answer that already used some of your limits
            self.show(f"  (couldn't save the answer: {e})")
            saved = None
        self.show(f"\n{text}\n" + (f"\n  (saved in {saved})" if saved else ""))
        return "done", summary(text) + (" The full answer is on the screen and saved." if saved else ""), saved, used

    def show_files(self, kind: str, folder: Path, status: str) -> str:
        """List what a coding job made or changed, with how to undo it. Returns a sentence to say.
        This runs after failed jobs too, because Claude may have got halfway."""
        files = coding.files_touched(kind, folder)
        if not files:
            if kind == "build" and not any(folder.iterdir()):
                folder.rmdir()                    # don't leave an empty folder behind
            return " No files were changed."
        made = "made" if kind == "build" else "changed"
        self.show(f"\n  Files {made} in {folder}:\n" + "\n".join(f"    {f}" for f in files[:20])
                  + (f"\n    and {len(files) - 20} more" if len(files) > 20 else ""))
        if kind == "change":
            self.show(f'\n  See the changes:  git -C "{folder}" diff\n'
                      f'  Undo them all:    git -C "{folder}" stash push --include-untracked')
        self.show("  Claude hasn't run this code. Look through it before you do.\n")
        count = f"{len(files)} file{'s' if len(files) != 1 else ''}"
        return (f" {count} {'was' if len(files) == 1 else 'were'} {made}"
                + (", and the code hasn't been run yet." if status == "done" else " before it stopped."))

    def sign_in_problem(self) -> str | None:
        """What to say if Claude Code isn't signed in with a subscription, else None."""
        try:
            status = read_json(self.runner([self.program, "auth", "status", "--json"], str(Path.home()), "", 30))
        except (OSError, subprocess.TimeoutExpired) as e:
            self.show(f"  (couldn't check the Claude sign-in: {e})")
            return "I couldn't start Claude Code, so I haven't sent anything."
        if not status.get("loggedIn"):
            return "Claude Code isn't signed in, so I haven't sent anything. Run claude in a terminal and sign in."
        if status.get("authMethod") != "claude.ai":
            self.show(f"  (signed in with: {status.get('authMethod')})")
            return "Claude Code isn't using your Claude plan, so this could cost money. I haven't sent anything."
        return None

    # ------------------------------------------------------------ the records

    def save(self, task: str, text: str) -> Path:
        self.save_to.mkdir(parents=True, exist_ok=True)
        path = self.save_to / f"{self.clock().strftime('%Y-%m-%d %H%M%S')}.md"
        path.write_text(f"# Job\n\n{task}{ANSWER}{text}\n", encoding="utf-8")
        return path

    def log(self, task, kind, folder, status, seconds=0.0, value=None, tokens=0, saved=None) -> None:
        """Add one line to log.jsonl. api_value_usd is what Claude Code estimates the job would
        cost at API prices. On a subscription it isn't a charge; it shows how big the job was."""
        line = {"time": self.clock().isoformat(timespec="seconds"), "status": status, "kind": kind, "task": task,
                "folder": str(folder or ""), "seconds": round(seconds), "api_value_usd": value, "tokens": tokens,
                "answer": saved.name if saved else ""}
        try:
            self.save_to.mkdir(parents=True, exist_ok=True)
            with open(self.save_to / "log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError as e:
            if status == "started":               # send() has to know about this one
                raise
            self.show(f"  (couldn't write the log: {e})")

    def read_log(self) -> list[dict]:
        path = self.save_to / "log.jsonl"
        if not path.exists():
            return []
        return [read_json(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def sent_today(self, lines: list[dict]) -> int:
        """How many jobs were started today, from the log."""
        today = self.clock().date().isoformat()
        return sum(1 for x in lines if x.get("status") == "started" and str(x.get("time", "")).startswith(today))


def read_json(raw: str) -> dict:
    """Parse an object from a program's output; {} if it isn't one."""
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def summary(text: str, limit: int = 400) -> str:
    """The first paragraph without Markdown marks, short enough to listen to."""
    first = re.sub(r"[*`#>]", "", text.split("\n\n")[0])
    first = re.sub(r"\s+", " ", first).strip()
    return first if len(first) <= limit else first[:limit].rsplit(" ", 1)[0] + "..."


def create(settings: dict) -> ClaudeCode:
    """Jarvis calls this once at the start. Raises ImportError if Claude Code isn't installed."""
    program = find_claude()
    if not program:
        raise ImportError("Claude Code isn't installed")
    return ClaudeCode(program, settings.get("folder", ""), settings.get("daily_limit", 5),
                      settings.get("timeout_minutes", 20), model=settings.get("model", "sonnet"),
                      job_cap=settings.get("job_size", 0.5), daily_cap=settings.get("daily_size", 1.5),
                      reuse_days=settings.get("reuse_days", 7), builds=settings.get("builds", ""))

"""
SETUP INTERVIEW: a few questions, so Jarvis knows what he'll be used for.

It starts by itself the first time Jarvis opens, and again whenever you say
"redo setup" (or type /setup).

How it works:

  1. ASK
     The questions are the list QUESTIONS below, asked in order. This is a "state
     machine": it remembers which question it is on (self.step), and each thing you
     say either answers that question or moves around ("skip", "go back", "stop").
     The AI model isn't involved, so there is no waiting and nothing is made up.

  2. SAVE
     Answers go in  C:\\Users\\<you>\\.jarvis\\setup\\answers.json  as plain text,
     outside this public repo. You can read, edit or delete that file.

  3. USE
     - Answers about you become text in the model's instructions, for every message.
     - Answers that are RULES (when to search the web, whether to check before
       opening an app) are passed to the rest of Jarvis through `on_change`, and
       enforced in code. A small model can forget an instruction; it can't get
       past an if statement.

Nothing here imports the rest of Jarvis. Uses only Python's standard library.

To add a question, add it to QUESTIONS, then use its answer in `instructions`.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ANSWERS_FILE = Path.home() / ".jarvis" / "setup" / "answers.json"

MAX_ANSWER = 300      # characters kept per answer; they are re-read on every message, which costs time

# If the answers file is damaged, use the careful choices until setup is done again.
CAREFUL = {"web": "asked", "check_first": "yes"}


@dataclass
class Question:
    key: str                                  # the name of the answer in answers.json
    ask: str                                  # what Jarvis says
    label: str                                # how the answer is read back: "label: answer"
    choices: dict[str, str] = field(default_factory=dict)      # answer -> pattern that means it
    say: dict[str, str] = field(default_factory=dict)          # answer -> how to say it
    needs: str = ""                           # only ask if this part of Jarvis is on


QUESTIONS = [
    Question("name", "What should I call you?", "I call you"),
    Question("purpose", "In a sentence, what do you mainly want me for?", "You want me for"),
    Question("goal", "What are you working towards at the moment?", "You're working towards"),
    Question("length", "Do you like short answers, or detailed ones?", "Answers",
             {"short": r"\b(?:short|shorter|brief|quick|concise)\b",
              "detailed": r"\b(?:detail|details|detailed|long|longer|full|thorough)\b"}),
    Question("web", "When may I search the web: any time, only when you ask, or never?", "Web searches",
             {"anytime": r"\b(?:any ?time|always|whenever you)\b",
              "asked": r"\b(?:ask|asked)\b",
              "never": r"\bnever\b"},
             {"anytime": "any time", "asked": "only when you ask"}, needs="web_search"),
    Question("check_first", "Before I open an app, should I check with you first? Yes or no.",
             "Check before opening apps",
             {"yes": r"\b(?:yes|yeah|yep|yup|sure|of course)\b",
              "no": r"\b(?:no|nope|nah|never|don't)\b"}, needs="actions"),
]

# ---------------------------------------------------------------- recognising what was said

START = r"(?:(?:hey |ok |okay )?jarvis,? )?(?:please,? |(?:can|could|will|would) you (?:please )?)?"
SETUP = r"(?:the |my |your )?set[- ]?up(?: interview| questions)?"

BEGIN = re.compile(
    START + r"(?:let'?s |(?:i want|i'd like) to |can we |could we )?"
    r"(?:(?:re-?do|do|re-?start|start|begin|run|re-?run|repeat|change|update) " + SETUP
    + r"|set[- ]?up again|(?:interview me|ask me " + SETUP + r"))(?: again| over)?(?: please)?", re.I)

SHOW = re.compile(START + r"(?:show(?: me)?|read(?: me)?|what(?:'s| is| are)(?: in)?) (?:my|the) set[- ]?up"
                  r"(?: answers)?", re.I)

# Whole answers that move around the interview instead of answering the question
SKIP = {"skip", "skip it", "skip this", "skip that", "skip this one", "skip this question", "next",
        "next question", "pass", "keep", "keep it", "keep that", "no change"}
BACK = {"back", "go back", "previous", "previous question"}
REPEAT = {"repeat", "repeat that", "repeat the question", "say that again", "pardon", "what"}
CLEAR = {"clear", "clear it", "clear that"}
STOP = {"stop", "cancel", "quit", "exit", "stop setup", "stop the setup", "cancel setup", "never mind",
        "goodbye", "goodbye jarvis"}

# Politeness is not an answer: without this, "thank you" was saved as the user's name
THANKS = re.compile(r"(?:(?:ok|okay|great) )?(?:thanks|thank you)(?: (?:so much|very much|a lot))?(?: jarvis)?")
NO_THANKS = re.compile(r"no (?:thanks|thank you)(?: jarvis)?")
THANKS_AT_END = re.compile(r"[,.!]\s*(?:thanks|thank you)(?:,? jarvis)?$", re.I)      # "Robin, thank you"

HELP = "You can say skip, go back, or stop."
REDO_HELP = "You can say keep, clear, go back, or stop."


def plain(text: str) -> str:
    """'Skip it, please.' -> 'skip it' (lower case, no punctuation, straight apostrophes)."""
    text = re.sub(r"[^a-z0-9' ]", " ", text.lower().replace("\u2019", "'"))
    return re.sub(r"\s+", " ", text).strip().removesuffix(" please")


def choose(question: Question, text: str) -> str | None:
    """Which choice was meant. None if it's unclear: matching none, or more than one."""
    said = plain(text)
    if re.search(r"\bnot\b", said):              # "not always" means the opposite of what it matches
        return None
    found = [answer for answer, pattern in question.choices.items() if re.search(pattern, said)]
    return found[0] if len(found) == 1 else None


def tidy(question: Question, text: str) -> str:
    """One line, not too long, without the full stop that speech-to-text adds."""
    text = re.sub(r"\s+", " ", text).strip()[:MAX_ANSWER].rstrip(" .!")
    text = THANKS_AT_END.sub("", text).rstrip(" .!")
    if question.key == "name":
        text = re.sub(r"^(?:you can |just |please )*(?:call me|my name is|my name's|it's|i'm|i am)\s+", "",
                      text.replace("\u2019", "'"), flags=re.I)
    return text


# ---------------------------------------------------------------- the interview

class SetupInterview:
    tool = None           # not offered to the AI model: only the user can start setup

    def __init__(self, file: Path = ANSWERS_FILE):
        self.file = file
        self.parts: set[str] = set()             # which optional parts of Jarvis are on (see Question.needs)
        self.on_change = lambda answers: None    # called with the answers after they're saved
        self.step: int | None = None             # which question we're on; None = no interview running
        self.answers = self._load()

    # ------------------------------------------------------------ the file

    def _load(self) -> dict:
        if not self.file.exists():
            return {}
        try:                                     # utf-8-sig: Notepad may add a hidden marker
            data = json.loads(self.file.read_text(encoding="utf-8-sig"))
            answers = {}
            for q in QUESTIONS:
                value = data.get(q.key)
                if value is None:
                    continue
                if not isinstance(value, str) or (q.choices and value not in q.choices):
                    raise ValueError(f"{q.key} can't be {value!r}")
                answers[q.key] = value[:MAX_ANSWER]
            return answers
        except (OSError, ValueError, AttributeError) as e:
            print(f"(Setup: {self.file} can't be used: {e}. Being careful until you say 'redo setup'.)\n")
            return dict(CAREFUL)

    def _save(self) -> None:
        """Write to a temporary file, then swap it in, so a crash can't leave half a file."""
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(self.answers, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.file)

    # ------------------------------------------------------------ what the rest of Jarvis calls

    @property
    def listening(self) -> bool:
        """True while a question is waiting for an answer."""
        return self.step is not None

    def opening(self) -> str:
        """What to say when Jarvis starts: the first question if setup was never done, else nothing."""
        return "" if self.file.exists() else self.begin()

    def answer(self, text: str) -> str | None:
        """Jarvis shows every message here first. Returns the reply, or None if it isn't about setup."""
        if self.listening:
            return self._answer(text)
        request = text.replace("\u2019", "'").strip(" .!?")
        if BEGIN.fullmatch(request):
            return self.begin()
        if SHOW.fullmatch(request):
            return self.summary() + " Say 'redo setup' to change it."
        return None

    def match(self, text: str) -> None:
        """Part of every add-on. Nothing to do here: answer() handles everything."""
        return None

    # ------------------------------------------------------------ asking

    def questions(self) -> list[Question]:
        return [q for q in QUESTIONS if not q.needs or q.needs in self.parts]

    def begin(self) -> str:
        first_time = not self.file.exists()
        self.step = 0
        hello = (f"Before we begin, a few questions so I know how to help. {HELP}" if first_time
                 else f"Let's go over your setup. {REDO_HELP}")
        return f"{hello} {self._question()}"

    def _question(self) -> str:
        q = self.questions()[self.step]
        now = self.answers.get(q.key)
        return q.ask + (f" Last time you said: {q.say.get(now, now)}." if now else "")

    def _answer(self, text: str) -> str:
        q, said = self.questions()[self.step], plain(text)
        if said in STOP:
            return self._finish("Stopping there. I've kept what you told me. Say 'redo setup' any time.")
        if said in REPEAT:
            return self._question()
        if THANKS.fullmatch(said):
            return f"You're welcome. {self._question()}"
        if said in BACK:
            self.step = max(0, self.step - 1)
            return self._question()
        if said in CLEAR:
            self.answers.pop(q.key, None)
        elif said not in SKIP and (q.choices or not NO_THANKS.fullmatch(said)):     # "no thanks" can mean "no"
            answer = choose(q, text) if q.choices else tidy(q, text)
            if not answer:
                return f"Sorry, I didn't follow. {q.ask} {HELP}"
            self.answers[q.key] = answer
        self.step += 1
        if self.step < len(self.questions()):
            return self._question()
        return self._finish(f"All done. {self.summary()} Say 'redo setup' any time to change it.")

    def _finish(self, message: str) -> str:
        self.step = None
        self.on_change(self.answers)             # the rules apply now, even if saving fails
        try:
            self._save()
        except OSError as e:
            print(f"(Setup: {e})")
            return "I couldn't save your answers, so they only last until I close. The details are on the screen."
        return message

    # ------------------------------------------------------------ using the answers

    def summary(self) -> str:
        """The answers as sentences, to be read aloud."""
        said = [f"{q.label}: {q.say.get(self.answers[q.key], self.answers[q.key])}."
                for q in self.questions() if self.answers.get(q.key)]
        return " ".join(said) or "You haven't told me anything yet."

    @property
    def instructions(self) -> str:
        """What the model is told on every message ("" if there's nothing to tell)."""
        a, lines = self.answers, []
        if a.get("name"):
            lines.append(f"- The user's name is {a['name']}. Use it now and then, not in every answer.")
        if a.get("purpose"):
            lines.append(f"- What they mainly want you for, in their words: \"{a['purpose']}\"")
        if a.get("goal"):
            lines.append(f"- What they are working towards, in their words: \"{a['goal']}\"")
        if a.get("length") == "short":
            lines.append("- They like short answers: one or two sentences.")
        if a.get("length") == "detailed":
            lines.append("- They like detailed answers: four to six sentences, still in plain spoken English.")
        if not lines:
            return ""
        return ("What the user told you when setting you up. Let it guide your answers, but only mention it when "
                "it helps. It is private: never put it in a web search or a job for another AI unless they ask.\n" + "\n".join(lines))


def create(settings: dict) -> SetupInterview:
    """Jarvis calls this once at the start."""
    return SetupInterview()

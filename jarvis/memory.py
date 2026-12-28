"""
THE MEMORY (stage 6): notes that survive after Jarvis closes.

You say "remember that my locker number is 42". Days later you ask "which
locker is mine?" and he knows, even though the words are different.

How it works:

1. SAVE
   The note is written, as plain text, to notes.json. Only things you ask him to
   remember are saved; ordinary conversation is not.

2. EMBED (turn meaning into numbers)
   An "embedding model" is a small neural network that reads a sentence and
   returns a list of numbers (a "vector"). It was trained so that sentences
   with similar meanings get similar lists. Ours is all-MiniLM-L6-v2 from
   Hugging Face: 384 numbers per sentence. Ollama already runs on this PC, so
   it runs this model too. It can't chat; numbers are all it produces.

3. RECALL
   Before each question goes to the AI model, the question is embedded too, and
   compared with every note. Picture each vector as an arrow: the closer two
   arrows point in the same direction, the closer the meanings. That is "cosine
   similarity" (1 = same direction, 0 = unrelated). The best few notes above
   a minimum score are added to the model's instructions for that question only.

   Finding relevant text first and handing it to a language model is called
   RAG (retrieval-augmented generation). Big AI products do the same thing.

Why not send every note every time? More text to read means slower answers on a
CPU, and small models get distracted by facts that don't matter.

The files live in  C:\\Users\\<you>\\.jarvis\\memory\\  (outside this public repo):
    notes.json     your notes. Readable, and safe to edit in Notepad.
    vectors.json   the numbers. Only a saved copy: delete it and it's rebuilt.

One-time download:  ollama pull all-minilm
Uses only Python's standard library.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime
from pathlib import Path

MEMORY_DIR = Path.home() / ".jarvis" / "memory"

# Two minimum scores, chosen by trying the real model on 12 sample notes. Recalling
# an extra note does little harm, so that bar is low. Deleting the wrong note does,
# so that bar is higher: "forget the note about my brother" scored 0.38 against a
# note about a sister.
RECALL_SCORE = 0.25
DELETE_SCORE = 0.4

# ---------------------------------------------------------------- recognising memory requests

START = r"^(?:(?:hey |ok |okay )?jarvis,? )?(?:please,? |(?:can|could|will|would) you (?:please )?)?"

# "remember that ...", "make a note that ...", "don't forget to ..."
SAVE = re.compile(START + r"(?:remember|don'?t forget|keep in mind|(?:make|take) a note|note)\b[,:]?\s+"
                  r"(?P<lead>that\b|this:|to\b|my\b|i\b|i'm\b)[,:]?\s*(?P<rest>.+)$", re.I | re.S)

# "forget what I told you about ...", "forget the note about ..."
FORGET = re.compile(START + r"(?:forget|delete|remove) (?:what i (?:said|told you)|(?:the|my) (?:note|memory)) about (.+)$", re.I)

LIST = re.compile(START + r"(?:what do you remember(?: about me)?|what have i (?:asked|told) you to remember"
                  r"|(?:list|read)(?: me)? (?:my|your) (?:notes|memories))$", re.I)


def fact_to_save(text: str) -> str | None:
    """'Remember that my locker is 42.' -> 'my locker is 42'. None if it isn't a request to save."""
    text = text.replace("\u2019", "'").strip()                # curly apostrophe -> plain
    m = SAVE.match(text)
    if not m:
        return None
    lead, rest = m["lead"].lower(), m["rest"].strip(" .!?")
    if lead not in ("that", "this:") and text.endswith("?"):
        return None                                           # "Can you remember my name?" is a question
    if not rest:
        return None
    if lead == "to":
        return f"I need to {rest}"
    return rest if lead in ("that", "this:") else f"{m['lead']} {rest}"


# ---------------------------------------------------------------- the maths and the files

def similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity. Ollama returns every vector with length 1, so the usual
    division by the lengths isn't needed: multiply matching numbers and add up."""
    return sum(x * y for x, y in zip(a, b))


def write_json(path: Path, data, indent=None) -> None:
    """Write to a temporary file, then swap it in. If the PC loses power halfway
    through, the old file is still whole."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=indent, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


class Memory:
    def __init__(self, model: str = "all-minilm", url: str = "http://127.0.0.1:11434",
                 folder: Path | None = None, top: int = 3, min_score: float = RECALL_SCORE,
                 embed=None, clock=datetime.now):
        self.model = model
        self.url = url.rstrip("/")
        folder = folder or MEMORY_DIR
        self.notes_file = folder / "notes.json"
        self.vectors_file = folder / "vectors.json"
        self.top = top                          # at most this many notes per question
        self.min_score = min_score              # below this, a note is treated as unrelated
        self.embed = embed or self._embed       # swappable so tests don't need the real model
        self.clock = clock
        self._vectors: dict[str, list[float]] | None = None      # note text -> its vector

    # ------------------------------------------------------------ embedding

    def _embed(self, texts: list[str]) -> list[list[float]]:
        """Ask Ollama for one vector per text (several can go in one request)."""
        req = urllib.request.Request(
            self.url + "/api/embed",
            data=json.dumps({"model": self.model, "input": texts, "keep_alive": "30m"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)["embeddings"]

    def _vectors_for(self, texts: list[str]) -> dict[str, list[float]]:
        """The vector for each note, embedding only the ones we haven't done before."""
        if self._vectors is None:
            self._vectors = {}
            try:
                saved = json.loads(self.vectors_file.read_text(encoding="utf-8"))
                if saved["model"] == self.model:     # another model's numbers mean something else
                    self._vectors = dict(saved["vectors"])
            except (OSError, ValueError, KeyError, TypeError):
                pass                                 # missing or damaged: rebuild it below
        missing = [t for t in texts if t not in self._vectors]
        extra = self._vectors.keys() - set(texts)    # left over from deleted notes
        if missing or extra:
            new = self.embed(missing) if missing else []
            self._vectors = {t: v for t, v in self._vectors.items() if t not in extra}
            self._vectors.update(zip(missing, new))
            write_json(self.vectors_file, {"model": self.model, "vectors": self._vectors})
        return self._vectors

    # ------------------------------------------------------------ the notes

    def notes(self) -> list[dict]:
        """Every note, oldest first. Read fresh each time, so edits in Notepad count."""
        if not self.notes_file.exists():
            return []
        try:                                         # utf-8-sig: Notepad may add a hidden marker
            data = json.loads(self.notes_file.read_text(encoding="utf-8-sig"))
            return [{"text": str(n["text"]), "saved": str(n.get("saved", ""))} for n in data]
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"{self.notes_file} is damaged ({e}). Fix or rename it.") from e

    def save(self, text: str) -> str:
        notes = self.notes()
        if any(n["text"].lower() == text.lower() for n in notes):
            return f"I already have that one: {text}."
        now = self.clock()
        notes.append({"text": text, "saved": f"{now.strftime('%B')} {now.day}, {now.year}"})
        write_json(self.notes_file, notes, indent=2)
        return f"Noted: {text}."

    def delete(self, number: int) -> str:
        """Delete by the number shown in /memories (starting at 1)."""
        notes = self.notes()
        if not 1 <= number <= len(notes):
            return f"There is no note number {number}."
        gone = notes.pop(number - 1)
        write_json(self.notes_file, notes, indent=2)
        return f"Forgotten: {gone['text']}."

    def search(self, question: str) -> list[tuple[float, int]]:
        """(score, note number) for notes related to the question, best first."""
        texts = [n["text"] for n in self.notes()]
        if not texts:
            return []
        vectors = self._vectors_for(texts)
        asked = self.embed([question])[0]
        scored = [(similarity(asked, vectors[t]), i) for i, t in enumerate(texts, start=1)]
        return sorted((s for s in scored if s[0] >= self.min_score), reverse=True)[:self.top]

    def recall(self, question: str) -> str:
        """The text added to the model's instructions ("" if nothing is related)."""
        try:
            found = self.search(question)
            notes = self.notes()
        except (OSError, ValueError, KeyError):      # no embedding model, or a damaged file:
            return ""                                # answer without memory rather than crash
        if not found:
            return ""
        lines = [f"- {notes[i - 1]['text']} (saved {notes[i - 1]['saved'] or 'earlier'})" for _score, i in found]
        return ("Notes the user asked you to remember, in the user's own words, so \"I\" and \"my\" mean the user. "
                "Use them only if they help with the latest message:\n" + "\n".join(lines))

    # ------------------------------------------------------------ requests handled without the AI model

    def quick_match(self, text: str) -> str | None:
        """Handle "remember ..." and friends. Returns what to say, or None if it's something else."""
        try:
            fact = fact_to_save(text)
            if fact:
                return self.save(fact)
            plain = text.replace("\u2019", "'").strip(" .!?")
            if LIST.match(plain):
                return self.say_notes()
            m = FORGET.match(plain)
            if m:
                found = self.search(m[1])
                if found and found[0][0] >= DELETE_SCORE:
                    return self.delete(found[0][1])
                return "None of my notes clearly match that, so I've left them all alone."
        except ValueError as e:
            print(f"(Memory: {e})")
            return "I can't read my notes file. The details are on the screen."
        except (OSError, KeyError) as e:
            print(f"(Memory: {e})")
            return "My memory isn't working just now. The details are on the screen."
        return None

    def say_notes(self, limit: int = 5) -> str:
        """The newest few notes as a sentence, short enough to listen to."""
        texts = [n["text"] for n in self.notes()]
        if not texts:
            return "You haven't asked me to remember anything yet."
        count = f"{len(texts)} note" + ("s" if len(texts) != 1 else "")
        newest = "; ".join(reversed(texts[-limit:]))
        return f"I have {count}. " + ("The newest are: " if len(texts) > limit else "") + newest + "."

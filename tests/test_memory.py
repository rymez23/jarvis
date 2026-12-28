"""
Tests for the memory (stage 6). A fake embedder stands in for the real model: it
scores a sentence against three topics, so "meaning" is simple and predictable.
Notes go to a temporary folder, never to your real ones.
Run with:  python -m pytest
"""
import json
from datetime import datetime

import pytest

from jarvis import main
from jarvis.brain import Brain
from jarvis.main import memory_command, respond
from jarvis.memory import Memory, fact_to_save
from jarvis.tools import Actions
from tests.test_brain import FakeOllama, server  # noqa: F401  (server is a pytest fixture)

TOPICS = [("locker", "gym"), ("sister", "ana", "sibling"), ("coffee", "drink")]


def fake_embed(texts):
    vectors = []
    for text in texts:
        v = [float(any(word in text.lower() for word in topic)) for topic in TOPICS]
        length = sum(x * x for x in v) ** 0.5 or 1.0
        vectors.append([x / length for x in v])
    return vectors


@pytest.fixture
def memory(tmp_path):
    return Memory(folder=tmp_path / "memory", embed=fake_embed, clock=lambda: datetime(2026, 12, 28))


# ---------------------------------------------------------------- what counts as "remember this"

@pytest.mark.parametrize("said, saved", [
    ("Remember that my locker number is 42.", "my locker number is 42"),
    ("Jarvis, please remember that Ana likes tea", "Ana likes tea"),
    ("Remember, my sister is called Ana.", "my sister is called Ana"),
    ("Can you remember that I park on level 3?", "I park on level 3"),
    ("Make a note that the brief is due Friday", "the brief is due Friday"),
    ("Don\u2019t forget to buy milk", "I need to buy milk"),
    ("Remember this: the spare key is under the mat", "the spare key is under the mat"),
    ("Can you remember my name?", None),
    ("Do you remember my name?", None),
    ("Remember when we talked about space?", None),
    ("Open Notepad", None),
])
def test_fact_to_save(said, saved):
    assert fact_to_save(said) == saved


# ---------------------------------------------------------------- saving, finding, deleting

def test_notes_survive_a_restart_and_are_found_by_meaning(memory, tmp_path):
    memory.quick_match("Remember that my locker number is 42")
    memory.quick_match("Remember that my sister is called Ana")
    restarted = Memory(folder=tmp_path / "memory", embed=fake_embed)
    found = restarted.recall("Which one is mine at the gym?")
    assert "my locker number is 42 (saved December 28, 2026)" in found and "Ana" not in found
    assert restarted.recall("Tell me a joke") == ""


def test_same_note_is_not_saved_twice(memory):
    memory.save("my locker number is 42")
    assert memory.save("My locker number is 42").startswith("I already have")
    assert len(memory.notes()) == 1


def test_forget_deletes_only_the_matching_note(memory):
    memory.save("my locker number is 42")
    memory.save("my sister is called Ana")
    assert memory.quick_match("Forget what I told you about my sibling") == "Forgotten: my sister is called Ana."
    assert memory.quick_match("Forget the note about the moon") .startswith("None of my notes clearly match")
    assert memory.quick_match("Forget about work, tell me a joke") is None
    assert [n["text"] for n in memory.notes()] == ["my locker number is 42"]


def test_forget_needs_a_closer_match_than_recall(tmp_path):
    # every note scores 0.38 against every question: enough to mention, not to delete
    m = Memory(folder=tmp_path, embed=lambda texts: [[1.0, 0.0] if "sister" in t else [0.38, 0.925] for t in texts])
    m.save("my sister is called Ana")
    assert "Ana" in m.recall("Do I have a brother?")
    assert "left them all alone" in m.quick_match("Forget the note about my brother")
    assert len(m.notes()) == 1


def test_listing(memory):
    assert "haven't asked me" in memory.quick_match("What do you remember about me?")
    for i in range(7):
        memory.save(f"fact {i}")
    said = memory.quick_match("What do you remember?")
    assert said.startswith("I have 7 notes. The newest are: fact 6;") and "fact 1" not in said


def test_typed_commands(memory):
    memory.save("my locker number is 42")
    assert memory_command(memory, "/memories") == "  1. my locker number is 42  (December 28, 2026)"
    assert "which one" in memory_command(memory, "/forget")
    assert memory_command(memory, "/forget 5") == "There is no note number 5."
    assert memory_command(memory, "/forget 1") == "Forgotten: my locker number is 42."
    assert memory_command(None, "/memories") == "(memory is off)"


# ---------------------------------------------------------------- the saved vectors

def test_vectors_are_reused_and_rebuilt_when_the_model_changes(tmp_path):
    embedded = []

    def counting(texts):
        embedded.extend(texts)
        return fake_embed(texts)

    Memory("a", folder=tmp_path, embed=counting).save("my locker number is 42")
    Memory("a", folder=tmp_path, embed=counting).recall("gym")
    Memory("a", folder=tmp_path, embed=counting).recall("gym")
    assert embedded.count("my locker number is 42") == 1
    Memory("b", folder=tmp_path, embed=counting).recall("gym")
    assert embedded.count("my locker number is 42") == 2


# ---------------------------------------------------------------- when things go wrong

def test_a_damaged_notes_file_is_never_overwritten(memory):
    memory.save("my locker number is 42")
    memory.notes_file.write_text("[oops", encoding="utf-8")
    assert "can't read my notes" in memory.quick_match("Remember that Ana likes tea")
    assert memory.recall("gym") == ""
    assert memory.notes_file.read_text(encoding="utf-8") == "[oops"


def test_answers_carry_on_without_the_embedding_model(tmp_path):
    m = Memory(url="http://127.0.0.1:9", folder=tmp_path)         # nothing listens on port 9
    assert m.quick_match("Remember that my locker number is 42") == "Noted: my locker number is 42."
    assert m.recall("gym") == ""


# ---------------------------------------------------------------- working with the other parts

def test_related_notes_reach_the_model_for_that_question_only(server, memory):  # noqa: F811
    memory.save("my locker number is 42")
    b = Brain("m", "be Jarvis", server, context=lambda: "It is Monday.", recall=memory.recall)
    b.ask("where is my gym stuff")
    prompt = FakeOllama.received[-1]["messages"][0]["content"]
    assert prompt.startswith("be Jarvis\n\nIt is Monday.\n\nNotes the user asked") and "locker number is 42" in prompt
    b.ask("tell me a joke")
    assert FakeOllama.received[-1]["messages"][0]["content"] == "be Jarvis\n\nIt is Monday."


def test_remember_wins_over_actions(server, memory, tmp_path):  # noqa: F811
    b = Brain("m", "p", server)
    reply = respond(b, Actions(brief_path=tmp_path / "none.html"), "Remember that the brief is due Friday", memory)
    assert reply.text == "Noted: the brief is due Friday."
    assert b.history[-1]["content"] == reply.text and FakeOllama.received == []


def test_memory_is_off_until_its_model_is_downloaded(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("jarvis.memory.MEMORY_DIR", tmp_path)
    settings = {"ollama_url": "http://127.0.0.1:9", "memory": {"enabled": True, "model": "all-minilm"}}
    monkeypatch.setattr(main, "installed_models", lambda url: ["gemma4:e2b"])
    assert main.load_memory(settings) is None
    assert "ollama pull all-minilm" in capsys.readouterr().out
    monkeypatch.setattr(main, "installed_models", lambda url: ["all-minilm:latest", "gemma4:e2b"])
    assert main.load_memory(settings) is not None

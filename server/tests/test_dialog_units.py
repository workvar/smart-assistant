"""Wake phrase matching, sentences, interruptions, echo, knowledge and settings."""
from __future__ import annotations

import time

import pytest

from app.device.utterance import strip_wake_phrase
from app.dialog.history import ConversationMemory
from app.dialog.interrupts import command_of, merge_while_thinking, relation
from app.dialog.prompts import InterruptNote, build_messages, system_message
from app.knowledge.chunker import chunk_text
from app.knowledge.extract import ExtractError, extract_text
from app.settings import ReplySettings, SettingsStore, describe
from app.speech.echo_guard import EchoGuard
from app.speech.sentences import SentenceSplitter
from app.training.quality import assess
from app.wake.phrase_match import match_score

PHRASES = ["Hello Smart Assistant", "Hi Smart Assistant"]


@pytest.mark.parametrize("text", ["hello smart assistant", "Hello, Smart Assistant.", "hi smart assistant can you help", "hey smart assistant", "hello smart assistants"])
def test_wake_phrase_variants_match(text):
    assert match_score(text, PHRASES) >= 0.7


@pytest.mark.parametrize("text", ["tell me about sports", "help me", "hello there", "where is the library", "hello", "I need assistance"])
def test_other_speech_does_not_match(text):
    assert match_score(text, PHRASES) < 0.7


def test_strip_wake_phrase_from_request():
    assert strip_wake_phrase("Hello Smart Assistant, what are the fees?", PHRASES, {}) == "what are the fees?"
    assert strip_wake_phrase("smart assistant where is the library", PHRASES, {}) == "where is the library"
    assert strip_wake_phrase("hello there friend", PHRASES, {}) == "hello there friend"


def test_sentence_splitter_streams_sentences_and_respects_decimals():
    s = SentenceSplitter()
    out = []
    for token in "The fee is 3.5 lakh per year. Dr. Rao handles admissions! Ask at room 4".split(" "):
        out += s.feed(token + " ")
    out.append(s.flush())
    assert out == ["The fee is 3.5 lakh per year.", "Dr. Rao handles admissions!", "Ask at room 4"]


def test_sentence_splitter_releases_an_early_clause():
    s = SentenceSplitter(first_clause_chars=30)
    out = s.feed("The library is on the second floor, next to the reading room, and it opens")
    assert out and out[0].endswith(",")


@pytest.mark.parametrize("text,kind", [
    ("stop", "stop"), ("okay stop", "stop"), ("never mind", "stop"), ("that's enough", "stop"),
    ("bas", "stop"), ("can you repeat that", "repeat"), ("say that again", "repeat"),
    ("can you stop by the office and tell me the fee for the hostel", None), ("what are the fees", None),
])
def test_command_detection(text, kind):
    assert command_of(text) == kind


def test_relation_classification():
    q = "what are the hostel fees"
    assert relation(q, "and what about the mess charges") == "related"
    assert relation(q, "is it cheaper for girls") == "related"
    assert relation(q, "no, I meant the library timings") == "correction"
    assert relation(q, "who is the principal of the college") == "new_topic"
    assert relation(q, "how much are hostel rooms per month") == "related"
    assert relation(q, "who is the principal", similarity=0.8) == "related"


def test_merge_while_thinking():
    assert merge_while_thinking("what are the fees", "for the hostel") == ("what are the fees for the hostel", "continuation")
    assert merge_while_thinking("what are the fees", "actually where is the library")[1] == "correction"


def test_interrupt_note_reaches_prompt():
    note = InterruptNote("related", "what are the hostel fees", "The hostel fee is fifty")
    msgs = build_messages("rules", [], "and the mess?", "Context:\n---\nfees\n---", note)
    assert msgs[0]["content"] == "rules"
    assert "interrupted your answer" in msgs[-1]["content"]
    assert msgs[-1]["content"].endswith("Visitor asks: and the mess?")
    sysmsg = system_message("rules", ReplySettings(max_words=20, tone="warm"))
    assert "at most 20 words" in sysmsg and "TONE: warm" in sysmsg


def test_echo_guard_recognises_the_assistant_hearing_itself():
    guard = EchoGuard()
    guard.record("The hostel fee is fifty thousand rupees per year.", 3.0)
    assert guard.is_echo("hostel fee is fifty thousand")
    assert not guard.is_echo("where is the library")


def test_memory_forgets_between_visitors():
    reset_after = [60.0]
    mem = ConversationMemory(3, lambda: reset_after[0])
    mem.add("q1", "a1")
    mem.add("q2", "a2", interrupted=True)
    assert "[the visitor interrupted here]" in mem.messages()[-1]["content"]
    reset_after[0] = 0.0
    time.sleep(0.01)
    mem.touch()
    assert len(mem) == 0


def test_chunker_keeps_headings_with_their_text():
    text = "Fees\n\nThe hostel fee is 50,000.\n\nLibrary\n\nOpen 8 am to 10 pm. " + "More. " * 300
    chunks = chunk_text(text, target=400)
    assert chunks[0].startswith("Fees\n")
    assert any(c.startswith("Library\n") for c in chunks)
    assert all(len(c) < 1200 for c in chunks)


def test_extract_text_and_errors():
    assert extract_text("a.md", "# Title\r\n\r\n\r\n\r\nBody".encode()) == "# Title\n\nBody"
    with pytest.raises(ExtractError):
        extract_text("a.exe", b"MZ")
    with pytest.raises(ExtractError):
        extract_text("empty.txt", b"   ")


def test_settings_store_validates_and_persists(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.update({"listen": {"end_silence_ms": 900}})
    with pytest.raises(ValueError):
        store.update({"listen": {"end_silence_ms": 900, "follow_up_s": 999}})
    assert store.current.listen.follow_up_s == 6.0, "a failed update changes nothing"
    with pytest.raises(ValueError):
        store.update({"audio": {"denoiser": "magic"}})
    again = SettingsStore(tmp_path / "s.json")
    assert again.current.listen.end_silence_ms == 900
    assert any(f["key"] == "threshold" for g in describe() for f in g["fields"])


def test_quality_checks():
    import numpy as np

    t = np.arange(16000) / 16000
    clip = np.concatenate([np.zeros(3000), 8000 * np.sin(2 * np.pi * 300 * t[:9000]), np.zeros(3000)]).astype(np.int16)
    assert assess(clip, "positive", 0.95, "hello smart assistant").accepted
    wrong = assess(clip, "positive", 0.3, "hello mara")
    assert not wrong.accepted and "did not sound like" in wrong.reasons[0]
    clipped = (np.sign(clip) * 32767).astype(np.int16)
    assert any("clipping" in r for r in assess(clipped, "positive", 0.95).reasons)
    assert not assess(clip, "negative", 0.9, "hello smart assistant").accepted
    assert not assess(clip[:8000], "background").accepted

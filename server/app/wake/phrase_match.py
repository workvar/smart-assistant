"""Fuzzy, sound-alike matching of a transcript against wake phrases.

Whisper spells names inconsistently ("Assistant", "assistants", "a system"), so exact
matching would reject real wake words. Words are reduced to a rough phonetic
key and compared with difflib over every window of the transcript that has a
similar number of words as the phrase.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Iterable, Mapping

_RULES = [
    (r"ph", "f"), (r"ck", "k"), (r"q", "k"), (r"x", "ks"), (r"z", "s"),
    (r"ee|ea|ie|ey", "i"), (r"oo|ou|ew", "u"), (r"(?<=[aeiou])y(?=[aeiou])", "i"), (r"y$", "i"),
    (r"h(?=[^aeiou]|$)", ""), (r"([a-z])\1+", r"\1"),
]


def normalize(text: str) -> list[str]:
    text = re.sub(r"[^a-zऀ-ॿ' ]+", " ", text.lower())
    return [w.strip("'") for w in text.split() if w.strip("'")]


def phonetic(word: str) -> str:
    out = word
    for pattern, repl in _RULES:
        out = re.sub(pattern, repl, out)
    return out


def _canonical(words: list[str], confusables: Mapping[str, Iterable[str]]) -> list[str]:
    lookup = {}
    for canon, alts in confusables.items():
        for alt in alts:
            lookup[alt.lower()] = canon.lower()
    joined = " ".join(words)
    for alt, canon in sorted(lookup.items(), key=lambda kv: -len(kv[0])):
        joined = re.sub(rf"\b{re.escape(alt)}\b", canon, joined)
    return joined.split()


def _word_score(target: list[str], window: list[str]) -> float:
    """Per-word similarity; the weakest word dominates, so "tell me" != "hi smart assistant"."""
    sims = [SequenceMatcher(None, t, w).ratio() for t, w in zip(target, window)]
    return 0.4 * (sum(sims) / len(sims)) + 0.6 * min(sims)


def match_score(transcript: str, phrases: Iterable[str],
                confusables: Mapping[str, Iterable[str]] | None = None) -> float:
    """Best similarity (0 to 1) of any phrase against any window of the text.

    Words are compared one to one in order. A window one word longer is also
    compared with spaces removed, which catches splits like "assist ant" for "assistant".
    """
    words = [phonetic(w) for w in _canonical(normalize(transcript), confusables or {})]
    if not words:
        return 0.0
    best = 0.0
    for phrase in phrases:
        target = [phonetic(w) for w in normalize(phrase)]
        if not target:
            continue
        k = len(target)
        for start in range(0, max(1, len(words) - k + 1)):
            window = words[start:start + k]
            if len(window) == k:
                best = max(best, _word_score(target, window))
        joined = "".join(target)
        for start in range(0, len(words) - k):
            window = "".join(words[start:start + k + 1])
            best = max(best, 0.9 * SequenceMatcher(None, joined, window).ratio())
    return best


def contains_phrase(transcript: str, phrases: Iterable[str],
                    confusables: Mapping[str, Iterable[str]] | None = None,
                    threshold: float = 0.75) -> bool:
    return match_score(transcript, phrases, confusables) >= threshold


def wake_prefix_words(transcript: str, phrases: Iterable[str],
                      confusables: Mapping[str, Iterable[str]] | None = None,
                      threshold: float = 0.8) -> int:
    """How many leading words of `transcript` are the wake phrase (or its tail)."""
    raw = transcript.split()
    words = _canonical(normalize(transcript), confusables or {})
    if len(words) != len(raw):
        return 0
    best = 0
    for phrase in phrases:
        target = [phonetic(w) for w in normalize(phrase)]
        for size in range(len(target), 0, -1):
            tail = " ".join(target[-size:])
            if len(words) >= size:
                head = " ".join(phonetic(w) for w in words[:size])
                if SequenceMatcher(None, tail, head).ratio() >= threshold:
                    best = max(best, size)
                    break
    return best

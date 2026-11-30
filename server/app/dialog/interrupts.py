"""Decide what an interruption means.

Two questions are answered here:
  1. Is the utterance a control command (stop, repeat) rather than a request?
  2. How does a new request relate to the one it interrupted?
"""
from __future__ import annotations

import re
from typing import Optional

import numpy as np

_STOP = re.compile(
    r"^(?:ok(?:ay)?[, ]+)?(?:please[, ]+)?(?:stop|cancel|never ?mind|nevermind|shut up|be quiet|quiet|"
    r"enough|that'?s (?:enough|all|fine|it)|forget it|no thanks|thank you(?: that'?s all)?|"
    r"bas|ruko|chup|rehne do)\b", re.I)
_REPEAT = re.compile(r"\b(?:repeat|say (?:that|it) again|come again|what did you say|pardon|sorry what)\b", re.I)
_CORRECTION = re.compile(r"^(?:no|nope|not that|actually|i mean|i meant|sorry|wait|instead)\b", re.I)
_FOLLOW_CUE = re.compile(
    r"^(?:and|also|but|so|then|what about|how about|and what|which|where is (?:it|that)|how much|"
    r"can i|is it|is there|does it|what time)\b", re.I)
_PRONOUN = re.compile(r"\b(?:it|that|this|those|these|they|them|there|its|their)\b", re.I)
_STOPWORDS = set("a an the is are was were to of in on for at by with and or but what where when "
                 "how who which do does can could would please tell me about i you your my".split())


def command_of(text: str) -> Optional[str]:
    """Return 'stop' or 'repeat' for short control utterances, else None."""
    clean = text.strip().strip(".!?").strip()
    words = clean.split()
    if not words:
        return None
    if len(words) <= 6 and _STOP.search(clean):
        return "stop"
    if len(words) <= 7 and _REPEAT.search(clean):
        return "repeat"
    return None


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zऀ-ॿ]+", text.lower()) if w not in _STOPWORDS and len(w) > 2}


def word_overlap(a: str, b: str) -> float:
    wa, wb = _content_words(a), _content_words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def cosine(a: Optional[np.ndarray], b: Optional[np.ndarray]) -> Optional[float]:
    if a is None or b is None:
        return None
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(np.dot(a, b) / denom) if denom else None


def relation(previous: str, new: str, similarity: Optional[float] = None) -> str:
    """Classify `new` against the interrupted `previous` request.

    Returns 'correction', 'related' or 'new_topic'.
    """
    head = " ".join(new.strip().split()[:4])
    if _CORRECTION.search(new.strip()):
        return "correction"
    if _FOLLOW_CUE.search(new.strip()) or _PRONOUN.search(head):
        return "related"
    if similarity is not None and similarity >= 0.62:
        return "related"
    if word_overlap(previous, new) >= 0.34:
        return "related"
    return "new_topic"


def merge_while_thinking(first: str, second: str) -> tuple[str, str]:
    """Combine a request with words the user added before the assistant answered.

    Returns (question, kind) where kind is 'correction' or 'continuation'.
    """
    if _CORRECTION.search(second.strip()):
        return second.strip(), "correction"
    joined = f"{first.rstrip(' .?!')} {second.strip()}"
    return joined.strip(), "continuation"

"""
Pi-side quick reply matcher.

Greetings and other low-information small-talk ("how are you", "good
morning", "thank you") don't need a 1-2 s LLM round-trip; the response
is always the same. We match the transcript here, pull a pre-rendered
WAV from the phrase cache, and skip the server entirely.

Patterns are kept forgiving: Whisper drops punctuation, varies casing,
and occasionally mishears short greetings. Each pattern returns a key
into phrases.QUICK_REPLIES so the cache lookup is by phrase string.
"""

from __future__ import annotations

import re
from typing import Optional


# Order matters: more specific patterns first. The first match wins.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # "Good morning" / "Good morning Maya" / "GM"
    ("good_morning", re.compile(r"\bgood\s+morning\b", re.IGNORECASE)),
    ("good_afternoon", re.compile(r"\bgood\s+afternoon\b", re.IGNORECASE)),
    ("good_evening", re.compile(r"\bgood\s+(evening|night)\b", re.IGNORECASE)),

    # "How are you / how's it going / how do you do / how have you been"
    ("how_are_you", re.compile(
        r"\b(how\s+(are|r)\s+you|how'?s\s+it\s+going|"
        r"how\s+have\s+you\s+been|how\s+do\s+you\s+do|"
        r"how'?s\s+everything|how'?s\s+your\s+day)\b",
        re.IGNORECASE,
    )),

    # "Who are you" / "What is your name"
    ("who_are_you", re.compile(
        r"\b(who\s+are\s+you|what'?s?\s+your\s+name|"
        r"what\s+is\s+your\s+name|introduce\s+yourself)\b",
        re.IGNORECASE,
    )),

    # "What can you do" / "What do you do" / "How can you help"
    ("what_can_you_do", re.compile(
        r"\b(what\s+can\s+you\s+do|what\s+do\s+you\s+do|"
        r"how\s+can\s+you\s+help|what'?s?\s+your\s+job)\b",
        re.IGNORECASE,
    )),

    # "Thank you" / "Thanks"
    ("thanks", re.compile(
        r"\b(thank\s+you(\s+(very\s+much|so\s+much))?|thanks|"
        r"thx|appreciate\s+it)\b",
        re.IGNORECASE,
    )),

    # Plain "Hi/Hello/Hey" greetings (optionally with "Maya").
    # Anchored so it does NOT match "hello john" (that's the DJ trigger
    # handled by easter_eggs.is_dj_request).
    ("hello", re.compile(
        r"^\s*(hi|hello|hey|namaste)(\s+maya)?[\s.!?]*$",
        re.IGNORECASE,
    )),

    # "Bye" / "Goodbye" / "See you"
    ("bye", re.compile(
        r"\b(good\s*bye|bye(\s+bye)?|see\s+you(\s+later)?|see\s+ya|"
        r"talk\s+to\s+you\s+later)\b",
        re.IGNORECASE,
    )),

    # "Are you there" / "Can you hear me"
    ("are_you_there", re.compile(
        r"\b(are\s+you\s+there|can\s+you\s+hear\s+me|you\s+there)\b",
        re.IGNORECASE,
    )),
]


def match(text: str) -> Optional[str]:
    """Return the quick-reply key for `text`, or None if no pattern matches."""
    if not text:
        return None
    stripped = text.strip()
    if not stripped:
        return None
    for key, pat in _PATTERNS:
        if pat.search(stripped):
            return key
    return None

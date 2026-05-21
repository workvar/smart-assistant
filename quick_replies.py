"""
Server-side quick reply matcher.

Mirrors raspberry-pi/quick_replies.py so the server can short-circuit
the LLM (and skip Kokoro TTS) for greetings and small-talk. The Pi
plays the cached WAV locally; the server just returns a marker telling
the Pi which quick-reply key fired.

Keep _PATTERNS and RESPONSES in sync with the Pi-side module — both
files should use identical keys.
"""

from __future__ import annotations

import re
from typing import Optional


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("good_morning", re.compile(r"\bgood\s+morning\b", re.IGNORECASE)),
    ("good_afternoon", re.compile(r"\bgood\s+afternoon\b", re.IGNORECASE)),
    ("good_evening", re.compile(r"\bgood\s+(evening|night)\b", re.IGNORECASE)),
    ("how_are_you", re.compile(
        r"\b(how\s+(are|r)\s+you|how'?s\s+it\s+going|"
        r"how\s+have\s+you\s+been|how\s+do\s+you\s+do|"
        r"how'?s\s+everything|how'?s\s+your\s+day)\b",
        re.IGNORECASE,
    )),
    ("who_are_you", re.compile(
        r"\b(who\s+are\s+you|what'?s?\s+your\s+name|"
        r"what\s+is\s+your\s+name|introduce\s+yourself)\b",
        re.IGNORECASE,
    )),
    ("what_can_you_do", re.compile(
        r"\b(what\s+can\s+you\s+do|what\s+do\s+you\s+do|"
        r"how\s+can\s+you\s+help|what'?s?\s+your\s+job)\b",
        re.IGNORECASE,
    )),
    ("thanks", re.compile(
        r"\b(thank\s+you(\s+(very\s+much|so\s+much))?|thanks|"
        r"thx|appreciate\s+it)\b",
        re.IGNORECASE,
    )),
    ("hello", re.compile(
        r"^\s*(hi|hello|hey|namaste)(\s+maya)?[\s.!?]*$",
        re.IGNORECASE,
    )),
    ("bye", re.compile(
        r"\b(good\s*bye|bye(\s+bye)?|see\s+you(\s+later)?|see\s+ya|"
        r"talk\s+to\s+you\s+later)\b",
        re.IGNORECASE,
    )),
    ("are_you_there", re.compile(
        r"\b(are\s+you\s+there|can\s+you\s+hear\s+me|you\s+there)\b",
        re.IGNORECASE,
    )),
]


# Mirror phrases.QUICK_REPLIES on the Pi. Used only when the client
# can't render from its local cache (e.g. cache miss after the Pi
# updated phrases.py but hasn't re-run prerender_voices.py).
RESPONSES: dict[str, str] = {
    "hello": "Hello! How can I help you today?",
    "good_morning": "Good morning! Welcome to Maya Devi University.",
    "good_afternoon": "Good afternoon! How can I help you?",
    "good_evening": "Good evening! How can I assist you?",
    "how_are_you": (
        "I'm doing great, thank you for asking. "
        "How can I help you today?"
    ),
    "who_are_you": (
        "I'm Maya, the AI receptionist for Maya Devi University."
    ),
    "what_can_you_do": (
        "I can help you with information about Maya Devi University. "
        "Courses, admissions, fees, contact details, and more."
    ),
    "thanks": "You're welcome! Anything else I can help with?",
    "bye": "Goodbye! Have a wonderful day.",
    "are_you_there": "Yes, I'm here. How can I help?",
}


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

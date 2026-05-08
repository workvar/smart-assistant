"""
Easter-egg phrase detection.

Whisper transcripts vary in punctuation/capitalisation, so the matchers
are forgiving: case-insensitive, optional apostrophes, flexible spacing.
"""

from __future__ import annotations

import re
from typing import Optional

# "It's party time", "Its party time", "party time"
_PARTY = re.compile(r"\b(it'?s\s+)?party\s+time\b", re.IGNORECASE)

# "Sing happy birthday", "Happy birthday", "Happy birthday Maya"
_BIRTHDAY = re.compile(r"\b(sing\s+)?happy\s+birth\s*day\b", re.IGNORECASE)

# "Hello John" / "Hi John" / "Hey John" / "Hello Johnny" — opens DJ
# mode. Maya says a greeting, then listens for the song name in a
# follow-up turn (no LLM round-trip). Whisper occasionally hears
# "Joan" instead of "John" so we allow that spelling too.
_DJ_REQUEST = re.compile(
    r"\b(hello|hi|hey)\s*[,.\-]?\s+(john(?:ny)?|jon|joan)\b",
    re.IGNORECASE,
)


def is_party(text: str) -> bool:
    return bool(text and _PARTY.search(text))


def is_birthday(text: str) -> bool:
    return bool(text and _BIRTHDAY.search(text))


def is_dj_request(text: str) -> bool:
    """True if the user is opening DJ mode ('Hello John')."""
    return bool(text and _DJ_REQUEST.search(text))

"""
Easter-egg phrase detection.

Whisper transcripts vary in punctuation/capitalisation, so the matchers
are forgiving: case-insensitive, optional apostrophes, flexible spacing.
"""

from __future__ import annotations

import re

# "It's party time", "Its party time", "party time"
_PARTY = re.compile(r"\b(it'?s\s+)?party\s+time\b", re.IGNORECASE)

# "Sing happy birthday", "Happy birthday", "Happy birthday Maya"
_BIRTHDAY = re.compile(r"\b(sing\s+)?happy\s+birth\s*day\b", re.IGNORECASE)


def is_party(text: str) -> bool:
    return bool(text and _PARTY.search(text))


def is_birthday(text: str) -> bool:
    return bool(text and _BIRTHDAY.search(text))

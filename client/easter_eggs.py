"""
Easter-egg phrase detection.

Whisper transcripts vary in punctuation/capitalisation, so the matchers
are forgiving: case-insensitive, optional apostrophes, flexible spacing.
"""

from __future__ import annotations

import re

from persona import dj_pattern, get_profile

# "It's party time", "Its party time", "party time"
_PARTY = re.compile(r"\b(it'?s\s+)?party\s+time\b", re.IGNORECASE)

# "Sing happy birthday", "Happy birthday", "Happy birthday <name>"
_BIRTHDAY = re.compile(r"\b(sing\s+)?happy\s+birth\s*day\b", re.IGNORECASE)

# "Hello <DJ name>" opens DJ mode. The name and its mis-hearings (for
# example "Joan" for "John") come from the profile's [dj] table; the
# pattern is None when DJ mode is disabled.
_DJ_REQUEST = dj_pattern(get_profile())


def is_party(text: str) -> bool:
    return bool(text and _PARTY.search(text))


def is_birthday(text: str) -> bool:
    return bool(text and _BIRTHDAY.search(text))


def is_dj_request(text: str) -> bool:
    """True if the user is opening DJ mode."""
    return bool(text and _DJ_REQUEST is not None and _DJ_REQUEST.search(text))

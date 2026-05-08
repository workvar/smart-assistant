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

# "Johnny say <song name>" — Whisper sometimes drops the comma after
# "Johnny" or splits "say" into a separate sentence, so we accept any
# punctuation/whitespace between the trigger and the query. Captures
# everything after "say" as the YouTube Music search query.
_MUSIC = re.compile(
    r"\bjohnny[\s,.\-:]+say[\s,.\-:]+(.+?)\s*[.!?]?\s*$",
    re.IGNORECASE,
)


def is_party(text: str) -> bool:
    return bool(text and _PARTY.search(text))


def is_birthday(text: str) -> bool:
    return bool(text and _BIRTHDAY.search(text))


def extract_music_query(text: str) -> Optional[str]:
    """Return the song name after the 'Hufflepuff' trigger, or None."""
    if not text:
        return None
    m = _MUSIC.search(text)
    if not m:
        return None
    query = m.group(1).strip(" \t.,!?:;-")
    return query or None

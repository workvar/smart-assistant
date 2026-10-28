"""
Server-side easter-egg phrase detection.

Mirrors raspberry-pi/easter_eggs.py so the server can short-circuit
the LLM/TTS pipeline before any tokens are generated. The Pi still
plays the actual party/birthday audio locally; the server just sends
back a marker telling the Pi which handler to run.

The DJ trigger ("Hello <name>") comes from the personalization profile.
"""
from __future__ import annotations

import re

from persona import dj_pattern, get_profile

_PARTY = re.compile(r"\b(it'?s\s+)?party\s+time\b", re.IGNORECASE)
_BIRTHDAY = re.compile(r"\b(sing\s+)?happy\s+birth\s*day\b", re.IGNORECASE)
_DJ_REQUEST = dj_pattern(get_profile())


def detect(text: str) -> str:
    """Return one of 'party', 'birthday', 'dj', or '' if no match."""
    if not text:
        return ""
    if _PARTY.search(text):
        return "party"
    if _BIRTHDAY.search(text):
        return "birthday"
    if _DJ_REQUEST is not None and _DJ_REQUEST.search(text):
        return "dj"
    return ""

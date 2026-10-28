"""Regex matchers that depend on the assistant's name (quick replies, DJ)."""

from __future__ import annotations

import re
from typing import List, Optional, Pattern, Tuple

from .schema import Profile

QuickPatterns = List[Tuple[str, Pattern[str]]]


def _alternation(words: List[str]) -> str:
    """Longest-first alternation so 'johnny' wins over 'john'."""
    ordered = sorted({w.strip().lower() for w in words if w.strip()},
                     key=len, reverse=True)
    return "|".join(re.escape(w) for w in ordered)


def quick_reply_patterns(profile: Profile) -> QuickPatterns:
    """Ordered (key, pattern) pairs; the first match wins."""
    names = [profile.identity.assistant_name, *profile.identity.alt_names]
    greet = _alternation(profile.matching.greeting_words)
    flags = re.IGNORECASE
    return [
        ("good_morning", re.compile(r"\bgood\s+morning\b", flags)),
        ("good_afternoon", re.compile(r"\bgood\s+afternoon\b", flags)),
        ("good_evening", re.compile(r"\bgood\s+(evening|night)\b", flags)),
        ("how_are_you", re.compile(
            r"\b(how\s+(are|r)\s+you|how'?s\s+it\s+going|"
            r"how\s+have\s+you\s+been|how\s+do\s+you\s+do|"
            r"how'?s\s+everything|how'?s\s+your\s+day)\b", flags)),
        ("who_are_you", re.compile(
            r"\b(who\s+are\s+you|what'?s?\s+your\s+name|"
            r"what\s+is\s+your\s+name|introduce\s+yourself)\b", flags)),
        ("what_can_you_do", re.compile(
            r"\b(what\s+can\s+you\s+do|what\s+do\s+you\s+do|"
            r"how\s+can\s+you\s+help|what'?s?\s+your\s+job)\b", flags)),
        ("thanks", re.compile(
            r"\b(thank\s+you(\s+(very\s+much|so\s+much))?|thanks|"
            r"thx|appreciate\s+it)\b", flags)),
        ("hello", re.compile(
            rf"^\s*({greet})(\s+(?:{_alternation(names)}))?[\s.!?]*$", flags)),
        ("bye", re.compile(
            r"\b(good\s*bye|bye(\s+bye)?|see\s+you(\s+later)?|see\s+ya|"
            r"talk\s+to\s+you\s+later)\b", flags)),
        ("are_you_there", re.compile(
            r"\b(are\s+you\s+there|can\s+you\s+hear\s+me|you\s+there)\b", flags)),
    ]


def match_quick_reply(patterns: QuickPatterns, text: str) -> Optional[str]:
    """Return the quick-reply key for `text`, or None."""
    stripped = (text or "").strip()
    if not stripped:
        return None
    for key, pattern in patterns:
        if pattern.search(stripped):
            return key
    return None


def dj_pattern(profile: Profile) -> Optional[Pattern[str]]:
    """'Hello <DJ name>' matcher, or None when DJ mode is disabled."""
    if not profile.dj.enabled:
        return None
    names = _alternation([profile.dj.name, *profile.dj.aliases])
    return re.compile(
        rf"\b(hello|hi|hey)\s*[,.\-]?\s+({names})\b", re.IGNORECASE)

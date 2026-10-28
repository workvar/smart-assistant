"""
Pi-side quick reply matcher.

Greetings and other low-information small-talk ("how are you", "good
morning", "thank you") don't need a 1-2 s LLM round-trip; the response
is always the same. We match the transcript here, pull a pre-rendered
WAV from the phrase cache, and skip the server entirely.

Patterns are built from the active personalization profile (including
the assistant's name) and return a key into phrases.QUICK_REPLIES.
"""

from __future__ import annotations

from typing import Optional

from persona import get_profile, match_quick_reply, quick_reply_patterns

_PATTERNS = quick_reply_patterns(get_profile())


def match(text: str) -> Optional[str]:
    """Return the quick-reply key for `text`, or None if no pattern matches."""
    return match_quick_reply(_PATTERNS, text)

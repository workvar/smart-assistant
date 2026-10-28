"""
Server-side quick reply matcher.

Short-circuits the LLM (and skips Kokoro TTS) for greetings and small
talk. The Pi plays the cached WAV locally; the server just returns a
marker telling the Pi which quick-reply key fired.

Patterns and responses come from the active personalization profile, so
the Pi and the server always agree on keys and wording.
"""

from __future__ import annotations

from typing import Optional

from persona import get_profile, match_quick_reply, quick_reply_patterns

_PROFILE = get_profile()
_PATTERNS = quick_reply_patterns(_PROFILE)

# Used only when the client can't render from its local cache.
RESPONSES: dict[str, str] = dict(_PROFILE.quick_replies)


def match(text: str) -> Optional[str]:
    """Return the quick-reply key for `text`, or None if no pattern matches."""
    return match_quick_reply(_PATTERNS, text)

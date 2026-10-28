"""
Fixed phrases the assistant speaks during the main loop.

The wording comes from the active personalization profile (see
server/personalization/profiles and server/personalization). These are pre-rendered to WAV at
startup so playback skips Piper's subprocess-startup cost on every
utterance, which matters on slow Pi hardware where each fresh TTS call
adds 1-2 s of latency.

Dynamic content (server responses, transcribed user text) is NOT here
and continues to go through live TTS.
"""

from persona import get_profile

_P = get_profile().phrases

STARTUP = _P["startup"]
GOODBYE = _P["goodbye"]
UNSUPPORTED_LANGUAGE = _P["unsupported_language"]
UNCLEAR = _P["unclear"]
FOLLOWUP_TIMEOUT = _P["followup_timeout"]

# DJ mode (YouTube Music playback).
DJ_GREETING = _P["dj_greeting"]
DJ_UNCLEAR = _P["dj_unclear"]
DJ_UNAVAILABLE = _P["dj_unavailable"]

# Rotated while waiting on the server response
CHECKING = tuple(_P["checking"])

# Test-mode utterance (not part of the main loop, but still fixed)
TTS_TEST = _P["tts_test"]

# Canned replies for common greetings and general questions. These bypass
# the LLM entirely; quick_replies.match() returns the dict key, and the
# cached WAV (pre-rendered by prerender_voices.py) plays directly.
QUICK_REPLIES = dict(get_profile().quick_replies)


def all_phrases() -> list[str]:
    """Every fixed phrase, deduped, for pre-rendering at startup."""
    return [
        STARTUP, GOODBYE, UNSUPPORTED_LANGUAGE, UNCLEAR,
        FOLLOWUP_TIMEOUT,
        DJ_GREETING, DJ_UNCLEAR, DJ_UNAVAILABLE,
        *CHECKING,
        *QUICK_REPLIES.values(),
    ]

"""
Fixed phrases Maya speaks during the main loop.

These are pre-rendered to WAV at startup so playback skips Piper's
subprocess-startup cost on every utterance — important on slow Pi
hardware where each fresh TTS call adds 1-2 s of latency.

Dynamic content (server responses, transcribed user text) is NOT here
and continues to go through live TTS.
"""

# Spoken once at startup
STARTUP = (
    "Hello! My name is Maya and I am here to assist you. "
    "Say Hello Maya to get started."
)

# Spoken once on shutdown
GOODBYE = "Goodbye! See you around!"

# Error responses
UNSUPPORTED_LANGUAGE = (
    "Sorry, I only support Hindi, English, and Hinglish. Please try again."
)
UNCLEAR = "Sorry, I didn't catch that. Please try again."

# Rotated while waiting on the server response
CHECKING = (
    "Let me check that for you.",
    "One moment please.",
    "I am new here, lemme find that out.",
    "Let me collect the information for you.",
)

# Test-mode utterance (not part of the main loop, but still fixed)
TTS_TEST = (
    "Hello! I am Maya, your college receptionist. "
    "Text to speech is working correctly."
)


def all_phrases() -> list[str]:
    """Every fixed phrase, deduped, for pre-rendering at startup."""
    return [STARTUP, GOODBYE, UNSUPPORTED_LANGUAGE, UNCLEAR, *CHECKING]

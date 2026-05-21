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
    "Welcome to Maya Devi University. "
    "I am your college's AI receptionist."
)

# Spoken once on shutdown
GOODBYE = "Goodbye! See you around!"

# Error responses
UNSUPPORTED_LANGUAGE = (
    "Sorry, I only support Hindi and English. Please try again."
)
UNCLEAR = "Sorry, I didn't catch that. Please try again."

# Spoken when a follow-up question times out (Maya asked something,
# the user didn't reply within the listening window). After this,
# Maya goes back to wake-word-only listening.
FOLLOWUP_TIMEOUT = (
    "I didn't hear a reply. I'll be here when you need me."
)

# DJ mode (YouTube Music playback). Maya hands the mic to "John" who
# greets the user and waits for the song request.
DJ_GREETING = "Your DJ is now taking requests."
DJ_UNCLEAR = "Sorry, I didn't catch the song name. Try again."
DJ_UNAVAILABLE = "Sorry, music is not available right now."

# Rotated while waiting on the server response
CHECKING = (
    "Let me check that for you.",
    "One moment please.",
    "Let me collect that information for you.",
)

# Test-mode utterance (not part of the main loop, but still fixed)
TTS_TEST = (
    "Hello! I am your college receptionist. "
    "Text to speech is working correctly."
)

# Canned replies for common greetings and general questions.
# These bypass the LLM entirely; quick_replies.match() returns the dict
# key, and the cached WAV (pre-rendered by prerender_voices.py) plays
# directly. Keys must stay in sync with quick_replies._PATTERNS.
QUICK_REPLIES = {
    "hello": "Hello! How can I help you today?",
    "good_morning": "Good morning! Welcome to Maya Devi University.",
    "good_afternoon": "Good afternoon! How can I help you?",
    "good_evening": "Good evening! How can I assist you?",
    "how_are_you": (
        "I'm doing great, thank you for asking. "
        "How can I help you today?"
    ),
    "who_are_you": (
        "I'm Maya, the AI receptionist for Maya Devi University."
    ),
    "what_can_you_do": (
        "I can help you with information about Maya Devi University. "
        "Courses, admissions, fees, contact details, and more."
    ),
    "thanks": "You're welcome! Anything else I can help with?",
    "bye": "Goodbye! Have a wonderful day.",
    "are_you_there": "Yes, I'm here. How can I help?",
}


def all_phrases() -> list[str]:
    """Every fixed phrase, deduped, for pre-rendering at startup."""
    return [
        STARTUP, GOODBYE, UNSUPPORTED_LANGUAGE, UNCLEAR,
        FOLLOWUP_TIMEOUT,
        DJ_GREETING, DJ_UNCLEAR, DJ_UNAVAILABLE,
        *CHECKING,
        *QUICK_REPLIES.values(),
    ]

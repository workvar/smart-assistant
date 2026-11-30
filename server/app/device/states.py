"""Device states shared with the Pi and the admin UI."""
from __future__ import annotations

from enum import Enum


class State(str, Enum):
    IDLE = "idle"
    WAKING = "waking"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    FOLLOW_UP = "follow_up"
    TRAINING = "training"
    ERROR = "error"


# States in which the wake word is being listened for.
WAKE_ARMED = {State.IDLE, State.FOLLOW_UP, State.THINKING, State.SPEAKING}

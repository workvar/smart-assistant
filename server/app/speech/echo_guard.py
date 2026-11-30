"""Recognise the assistant's own voice coming back through the microphone.

The server knows exactly which sentences it sent to the speaker and roughly
when each one will be audible (audio is sent faster than real time, so a
sentence can play several seconds after it was sent). If a "user" transcript
is mostly words the assistant is saying or just said, it is echo, not a person.
"""
from __future__ import annotations

import time
from collections import deque

from ..wake.phrase_match import normalize, phonetic


class EchoGuard:
    def __init__(self, tail_s: float = 3.0):
        self.tail_s = tail_s
        self._spoken: deque[tuple[float, float, str]] = deque()  # start, end, text
        self._playhead = 0.0

    def record(self, text: str, duration_s: float) -> None:
        """Register a sentence queued for playback lasting `duration_s`."""
        now = time.monotonic()
        start = max(now, self._playhead)
        self._playhead = start + duration_s
        self._spoken.append((start, self._playhead, text))
        self._trim()

    def clear(self) -> None:
        self._spoken.clear()
        self._playhead = 0.0

    def recent_text(self) -> str:
        """Text that is audible now or was in the last few seconds."""
        self._trim()
        now = time.monotonic()
        return " ".join(t for start, _, t in self._spoken if start <= now + 0.5)

    def overlap(self, transcript: str) -> float:
        """Fraction of transcript words found in what the assistant recently said."""
        heard = [phonetic(w) for w in normalize(transcript)]
        if not heard:
            return 0.0
        said = {phonetic(w) for w in normalize(self.recent_text())}
        if not said:
            return 0.0
        return sum(1 for w in heard if w in said) / len(heard)

    def is_echo(self, transcript: str, threshold: float = 0.6) -> bool:
        return self.overlap(transcript) >= threshold

    def _trim(self) -> None:
        cutoff = time.monotonic() - self.tail_s
        while self._spoken and self._spoken[0][1] < cutoff:
            self._spoken.popleft()

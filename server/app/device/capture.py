"""Endpointing: decide when the user started and finished speaking.

Uses the VAD probability with hysteresis, an adaptive end-of-speech silence
(longer when the words so far sound unfinished) and hard limits.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from ..audio.pcm import SAMPLE_RATE
from ..settings import ListenSettings

_UNFINISHED = re.compile(
    r"\b(?:and|or|but|so|the|a|an|of|to|for|with|about|in|on|at|from|my|your|is|are|"
    r"um+|uh+|erm|like|because|which|what|where|how|if|then)\s*[,.]?$", re.I)


class CaptureEvent(str, Enum):
    SPEECH_START = "speech_start"
    PAUSE = "pause"          # trailing silence reached the speculation point
    END = "end"
    NO_SPEECH = "no_speech"
    TOO_LONG = "too_long"


@dataclass
class UtteranceCapture:
    start: int                   # absolute sample index where capture began
    cfg: ListenSettings
    speech_already: bool = False
    after_wake: bool = False     # the tail of the wake phrase may still be audible

    def __post_init__(self) -> None:
        self.speech_start: Optional[int] = self.start if self.speech_already else None
        self.last_speech: int = self.start
        self._voiced_run = 0
        self._silence_run = 0
        self._paused_at: Optional[int] = None
        self.extended = False
        self.end: Optional[int] = None
        self._wake_tail = self.after_wake
        self.finished = False

    @property
    def has_speech(self) -> bool:
        return self.speech_start is not None

    def note_partial(self, text: str) -> None:
        """Hint from speculative ASR: an unfinished phrase earns more time."""
        self.extended = bool(_UNFINISHED.search(text.strip()))

    def feed(self, vad: float, frame_end: int, frame_len: int) -> Optional[CaptureEvent]:
        event = self._feed(vad, frame_end, frame_len)
        if self.finished:
            return None
        if event in (CaptureEvent.END, CaptureEvent.TOO_LONG, CaptureEvent.NO_SPEECH):
            self.finished = True
        return event

    def _feed(self, vad: float, frame_end: int, frame_len: int) -> Optional[CaptureEvent]:
        speaking = vad >= self.cfg.speech_threshold
        quiet = vad < self.cfg.speech_threshold * 0.6
        if self._wake_tail:
            # Ignore the end of "Hello Smart Assistant" itself: wait for a short gap, or
            # give up waiting if the user runs straight on into the question.
            self._silence_run = self._silence_run + frame_len if quiet else 0
            if self._silence_run >= _ms(150) or frame_end - self.start >= _ms(700):
                self._wake_tail = False
                self._silence_run = 0
                self._voiced_run = 0
            else:
                return None
        if speaking:
            self._voiced_run += frame_len
            self._silence_run = 0
            self.last_speech = frame_end
            self._paused_at = None
            if self.speech_start is None and self._voiced_run >= _ms(120):
                self.speech_start = frame_end - self._voiced_run
                return CaptureEvent.SPEECH_START
        elif quiet:
            self._voiced_run = 0
            self._silence_run += frame_len

        elapsed = frame_end - self.start
        if self.speech_start is None:
            if elapsed >= self.cfg.no_speech_timeout_s * SAMPLE_RATE:
                return CaptureEvent.NO_SPEECH
            return None
        if frame_end - self.speech_start >= self.cfg.max_utterance_s * SAMPLE_RATE:
            self.end = frame_end
            return CaptureEvent.TOO_LONG
        needed = self.cfg.extended_silence_ms if self.extended else self.cfg.end_silence_ms
        if self._silence_run >= _ms(needed):
            self.end = self.last_speech
            return CaptureEvent.END
        if self._paused_at is None and self._silence_run >= _ms(280):
            self._paused_at = self.last_speech
            return CaptureEvent.PAUSE
        return None


def _ms(ms: float) -> int:
    return int(ms * SAMPLE_RATE / 1000)

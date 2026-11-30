"""Stage two of wake detection: confirm the phrase with speech recognition."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable, Mapping, Protocol

import numpy as np

from ..speech.asr import AsrResult
from .phrase_match import match_score

log = logging.getLogger("smart_assistant.wake")


class Transcriber(Protocol):
    ready: bool

    async def atranscribe(self, pcm: np.ndarray, prompt: str | None = None,
                          language: str | None = None) -> AsrResult: ...


@dataclass(frozen=True)
class Verdict:
    accepted: bool
    score: float
    transcript: str
    reason: str


class WakeVerifier:
    def __init__(self, asr: Transcriber, phrases: Iterable[str],
                 confusables: Mapping[str, Iterable[str]] | None = None):
        self.asr = asr
        self.phrases = list(phrases)
        self.confusables = dict(confusables or {})

    async def verify(self, audio: np.ndarray, min_score: float,
                     recently_spoken: str = "") -> Verdict:
        if not self.asr.ready:
            return Verdict(True, 1.0, "", "asr unavailable, trusting detector")
        # No prompt on purpose: priming Whisper with the wake phrase makes it
        # "hear" the phrase in noise, which defeats the point of verifying.
        result = await self.asr.atranscribe(audio, prompt="", language="en")
        if result.no_speech_prob > 0.7 and result.avg_logprob < -0.8:
            return Verdict(False, 0.0, result.text, "no speech")
        # Confusables are near misses for training, not spellings to accept here.
        score = match_score(result.text, self.phrases)
        if score < min_score:
            return Verdict(False, score, result.text, "phrase not heard")
        if recently_spoken and match_score(recently_spoken, self.phrases) >= 0.85:
            # The assistant just said its own wake phrase; the mic heard the speaker.
            return Verdict(False, score, result.text, "echo of the assistant's own speech")
        return Verdict(True, score, result.text, "ok")

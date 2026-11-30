"""Record a training sample from the device microphone.

`speech` mode stops shortly after the speaker finishes (and trims silence);
`fixed` mode records for the full duration (room tone, background talk).
"""
from __future__ import annotations

import asyncio
from typing import Optional

import numpy as np

from ..audio.pcm import SAMPLE_RATE
from .pipeline import Frame

PAD = int(0.25 * SAMPLE_RATE)


class SampleRecorder:
    def __init__(self, mode: str, max_seconds: float, speech_threshold: float = 0.5):
        self.mode = mode
        self.max_samples = int(max_seconds * SAMPLE_RATE)
        self.threshold = speech_threshold
        self.future: asyncio.Future[np.ndarray] = asyncio.get_running_loop().create_future()
        self._frames: list[np.ndarray] = []
        self._speech_first: Optional[int] = None
        self._speech_last = 0
        self._count = 0
        self._silence_after = 0

    def feed(self, frame: Frame) -> None:
        if self.future.done():
            return
        self._frames.append(frame.raw)
        n = len(frame.raw)
        if frame.vad >= self.threshold:
            if self._speech_first is None:
                self._speech_first = self._count
            self._speech_last = self._count + n
            self._silence_after = 0
        elif self._speech_first is not None:
            self._silence_after += n
        self._count += n

        speech_done = (self.mode == "speech" and self._speech_first is not None
                       and self._silence_after >= int(0.5 * SAMPLE_RATE))
        if speech_done or self._count >= self.max_samples:
            self.future.set_result(self._result())

    def cancel(self) -> None:
        if not self.future.done():
            self.future.set_result(self._result())

    def _result(self) -> np.ndarray:
        audio = np.concatenate(self._frames) if self._frames else np.zeros(0, np.int16)
        if self.mode == "speech" and self._speech_first is not None:
            start = max(0, self._speech_first - PAD)
            end = min(len(audio), self._speech_last + PAD)
            audio = audio[start:end]
        return audio

"""Per-device audio front end: buffers, noise reduction, VAD and levels."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from ..audio.denoise import FrontEnd
from ..audio.levels import LevelMeter
from ..audio.pcm import FRAME_SAMPLES
from ..audio.ring_buffer import RingBuffer
from ..audio.vad import make_vad
from ..settings import AudioSettings

RING_SECONDS = 12.0


@dataclass(frozen=True)
class Frame:
    raw: np.ndarray       # as received
    filtered: np.ndarray  # high-passed (fed to the wake model by default)
    clean: np.ndarray     # denoised (fed to VAD and speech recognition)
    vad: float            # speech probability 0..1
    level_db: float
    end: int              # absolute sample index just after this frame


class AudioPipeline:
    def __init__(self, settings: Callable[[], AudioSettings], vad_factory=make_vad):
        self._settings = settings
        self.raw = RingBuffer(RING_SECONDS)
        self.clean = RingBuffer(RING_SECONDS)
        self.vad = vad_factory()
        self.levels = LevelMeter()
        self._front: FrontEnd | None = None
        self._carry = np.zeros(0, dtype=np.int16)
        self.dropped = 0
        self._last_seq: int | None = None

    def _frontend(self) -> FrontEnd:
        s = self._settings()
        sig = (s.denoiser, s.denoise_strength, s.highpass_hz)
        if self._front is None or self._front.signature != sig:
            self._front = FrontEnd(*sig)
        return self._front

    def track_seq(self, seq: int) -> None:
        if self._last_seq is not None and seq > self._last_seq + 1:
            self.dropped += seq - self._last_seq - 1
        self._last_seq = seq

    def push(self, pcm: np.ndarray) -> list[Frame]:
        """Accept any amount of audio; emit one Frame per 512 samples."""
        data = np.concatenate([self._carry, pcm]) if self._carry.size else pcm
        frames = []
        n = len(data) // FRAME_SAMPLES
        for i in range(n):
            frames.append(self._process(data[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES]))
        self._carry = data[n * FRAME_SAMPLES:].copy()
        return frames

    def _process(self, raw: np.ndarray) -> Frame:
        filtered, clean = self._frontend().process(raw)
        self.raw.write(raw)
        self.clean.write(clean)
        prob = float(self.vad(clean))
        level = self.levels.update(raw, prob >= 0.5)
        return Frame(raw, filtered, clean, prob, level, self.raw.total)

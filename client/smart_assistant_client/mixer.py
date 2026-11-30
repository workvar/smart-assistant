"""Playback mixing logic, independent of the audio device (so it is testable).

Holds the current speech stream and any earcon, applies volume and ducking
with smooth ramps, and reports when a stream has truly finished playing.
"""
from __future__ import annotations

import threading
from typing import Callable, Optional

import numpy as np

Report = Callable[[int, str], None]  # (stream_id, "started" | "drained" | "stopped")


class Mixer:
    def __init__(self, report: Report, max_seconds: float = 30.0, rate: int = 22050):
        self.rate = rate
        self._report = report
        self._lock = threading.Lock()
        self._speech = bytearray()
        self._cue = bytearray()
        self._max_bytes = int(max_seconds * rate) * 2
        self.stream_id: Optional[int] = None
        self._ended = False
        self._started = False
        self.volume = 0.8
        self._duck = 1.0
        self._duck_target = 1.0
        self._gain = 0.8
        self._fade_left = 0
        self._fade_total = 0

    # -------------------------------------------------------- control (any thread)
    def start(self, stream_id: int) -> None:
        with self._lock:
            self._finish_current("stopped")
            self.stream_id, self._ended, self._started = stream_id, False, False
            self._speech.clear()
            self._fade_left = 0

    def feed(self, stream_id: int, pcm: bytes) -> None:
        with self._lock:
            if stream_id != self.stream_id or self._fade_left:
                return  # stale audio from a stopped or replaced stream
            if len(self._speech) + len(pcm) <= self._max_bytes:
                self._speech.extend(pcm)

    def end(self, stream_id: int) -> None:
        with self._lock:
            if stream_id == self.stream_id:
                self._ended = True

    def stop(self, stream_id: Optional[int], fade_ms: int = 40) -> None:
        with self._lock:
            if self.stream_id is None or (stream_id is not None and stream_id != self.stream_id):
                return
            samples = max(1, int(self.rate * fade_ms / 1000))
            self._fade_total = self._fade_left = samples
            del self._speech[samples * 2:]

    def cue(self, pcm: bytes) -> None:
        with self._lock:
            self._cue = bytearray(pcm)

    def duck(self, level: float) -> None:
        self._duck_target = max(0.0, min(1.0, level))

    def unduck(self) -> None:
        self._duck_target = 1.0

    def set_volume(self, level: float) -> None:
        self.volume = max(0.0, min(1.0, level))

    # -------------------------------------------------------- audio thread
    def render(self, frames: int) -> bytes:
        """Produce exactly `frames` samples of output."""
        nbytes = frames * 2
        with self._lock:
            speech = np.zeros(frames, dtype=np.float32)
            chunk = bytes(self._speech[:nbytes])
            del self._speech[:nbytes]
            if chunk:
                speech[: len(chunk) // 2] = np.frombuffer(chunk, dtype=np.int16)
                if not self._started and self.stream_id is not None:
                    self._started = True
                    self._report(self.stream_id, "started")
            speech *= self._gain_ramp(frames)
            if self._fade_left:
                n = min(frames, self._fade_left)
                ramp = np.linspace(self._fade_left / self._fade_total, 0, n, dtype=np.float32)
                speech[:n] *= ramp
                speech[n:] = 0
                self._fade_left -= n
                if not self._fade_left:
                    self._finish_current("stopped")
            elif self.stream_id is not None and self._ended and not self._speech:
                self._finish_current("drained")

            cue = bytes(self._cue[:nbytes])
            del self._cue[:nbytes]
            if cue:
                speech[: len(cue) // 2] += np.frombuffer(cue, dtype=np.int16) * self.volume
        return np.clip(speech, -32768, 32767).astype(np.int16).tobytes()

    def _gain_ramp(self, frames: int) -> np.ndarray:
        self._duck += (self._duck_target - self._duck) * 0.5  # about 20 ms per block
        target = self.volume * self._duck
        ramp = np.linspace(self._gain, target, frames, dtype=np.float32)
        self._gain = target
        return ramp

    def _finish_current(self, event: str) -> None:
        if self.stream_id is not None:
            self._report(self.stream_id, event)
        self.stream_id = None
        self._speech.clear()
        self._ended = False
        self._fade_left = 0

    @property
    def busy(self) -> bool:
        return self.stream_id is not None or bool(self._cue)

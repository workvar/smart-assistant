"""Fixed-size audio history addressed by absolute sample index.

Every frame that enters a device pipeline is written here. Absolute indices
let other components say "give me audio from sample N onward" without caring
how much has wrapped around since.
"""
from __future__ import annotations

import numpy as np


class RingBuffer:
    def __init__(self, seconds: float, rate: int = 16000):
        self.capacity = int(seconds * rate)
        self.rate = rate
        self._buf = np.zeros(self.capacity, dtype=np.int16)
        self.total = 0  # samples ever written; the next sample's index

    def write(self, pcm: np.ndarray) -> None:
        n = len(pcm)
        if n >= self.capacity:
            self._buf[:] = pcm[-self.capacity:]
            self.total += n
            return
        start = self.total % self.capacity
        end = start + n
        if end <= self.capacity:
            self._buf[start:end] = pcm
        else:
            split = self.capacity - start
            self._buf[start:] = pcm[:split]
            self._buf[: n - split] = pcm[split:]
        self.total += n

    @property
    def oldest(self) -> int:
        return max(0, self.total - self.capacity)

    def read(self, start: int, end: int | None = None) -> np.ndarray:
        """Return samples [start, end) clipped to what is still held."""
        end = self.total if end is None else min(end, self.total)
        start = max(start, self.oldest)
        if end <= start:
            return np.zeros(0, dtype=np.int16)
        a, b = start % self.capacity, end % self.capacity
        if a < b or (end - start) == 0:
            return self._buf[a:b].copy()
        return np.concatenate([self._buf[a:], self._buf[:b]])

    def last(self, seconds: float) -> np.ndarray:
        return self.read(self.total - int(seconds * self.rate))

    def ms_to_samples(self, ms: float) -> int:
        return int(ms * self.rate / 1000)

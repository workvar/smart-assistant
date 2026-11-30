"""Regroup incoming frames into the block size a model expects."""
from __future__ import annotations

from typing import Iterator

import numpy as np


class Rechunker:
    def __init__(self, size: int):
        self.size = size
        self._pending = np.zeros(0, dtype=np.int16)

    def push(self, pcm: np.ndarray) -> Iterator[np.ndarray]:
        self._pending = np.concatenate([self._pending, pcm])
        while len(self._pending) >= self.size:
            block, self._pending = self._pending[: self.size], self._pending[self.size:]
            yield block

    def reset(self) -> None:
        self._pending = np.zeros(0, dtype=np.int16)

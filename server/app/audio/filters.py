"""Stateful streaming filters."""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, lfilter, lfilter_zi


class HighPass:
    """2nd-order Butterworth high-pass that keeps state across frames."""

    def __init__(self, cutoff_hz: float, rate: int = 16000):
        self.cutoff_hz = cutoff_hz
        self.enabled = cutoff_hz > 0
        if self.enabled:
            self._b, self._a = butter(2, cutoff_hz / (rate / 2), btype="highpass")
            self._zi = lfilter_zi(self._b, self._a) * 0.0

    def process(self, pcm: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return pcm
        out, self._zi = lfilter(self._b, self._a, pcm.astype(np.float32), zi=self._zi)
        return np.clip(out, -32768, 32767).astype(np.int16)

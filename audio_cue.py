"""
Short acknowledgment cue played the moment a wake-word is detected.

Using a synthesized rising chirp (~120 ms) instead of a TTS phrase keeps
the gap between wake-word detection and recording-start as small as
possible — important on slower hardware like a Raspberry Pi where
Piper's subprocess startup + speech playback can add 1-2 s of latency.

The chirp is generated once at startup, then played from a daemon thread
so the main loop can begin recording immediately.
"""

from __future__ import annotations

import logging
import threading

import numpy as np
import pyaudio

log = logging.getLogger("maya-client")


class WakeCue:
    """Plays a brief rising chirp non-blocking."""

    SAMPLE_RATE = 22050
    DURATION = 0.12      # seconds — short enough to feel instant
    AMPLITUDE = 0.25
    FREQ_START = 880     # Hz (A5)
    FREQ_END = 1320      # Hz (E6) — rising = "I'm listening"

    def __init__(self, pa: pyaudio.PyAudio, output_device_index: int = -1):
        self._pa = pa
        self._output_device_index = output_device_index
        self._buffer = self._build_chirp().tobytes()

    def _build_chirp(self) -> np.ndarray:
        n = int(self.DURATION * self.SAMPLE_RATE)
        # Linear-frequency chirp via cumulative phase.
        freqs = np.linspace(self.FREQ_START, self.FREQ_END, n)
        phase = 2 * np.pi * np.cumsum(freqs) / self.SAMPLE_RATE
        wave = (self.AMPLITUDE * np.sin(phase)).astype(np.float32)

        # Fade in/out to avoid clicks.
        fade = max(64, n // 8)
        wave[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
        wave[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
        return wave

    def play_async(self) -> None:
        """Fire-and-forget playback. Returns immediately."""
        threading.Thread(target=self._play_blocking, daemon=True).start()

    def _play_blocking(self) -> None:
        try:
            kwargs = dict(
                format=pyaudio.paFloat32,
                channels=1,
                rate=self.SAMPLE_RATE,
                output=True,
            )
            if self._output_device_index >= 0:
                kwargs["output_device_index"] = self._output_device_index
            stream = self._pa.open(**kwargs)
            stream.write(self._buffer)
            stream.stop_stream()
            stream.close()
        except Exception as e:
            # Cue is non-critical — never break the main loop over it.
            log.debug(f"WakeCue playback failed: {e}")

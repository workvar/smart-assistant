"""
Background "thinking" tone played while waiting on the LLM.

The PyAudio output stream is opened once at construction (via the
shared PyAudio instance) and reused across turns. Previously each
`start()` re-initialised PyAudio + opened a new stream, costing
150-300 ms before the first beep was audible — which the user
perceived as "the wait sound takes ages to come on after I stop
speaking". Pre-built audio frames mean the loop has zero per-call
allocation work.
"""
from __future__ import annotations

import logging
import threading

import numpy as np
import pyaudio

log = logging.getLogger("maya-client")


class ThinkingSound:
    """Plays a gentle looping tone in a background thread while the API is processing."""

    FREQ = 220          # Hz — low, unobtrusive
    AMPLITUDE = 0.12    # 0.0–1.0
    BEEP_SECS = 0.18    # duration of each tone pulse
    PAUSE_SECS = 0.35   # silence between pulses
    SAMPLE_RATE = 16000

    def __init__(self, pa: pyaudio.PyAudio, output_device_index: int = -1):
        self._pa = pa
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._output_device_index = output_device_index
        # Pre-build the PCM frames once — they never change.
        self._beep = self._generate_beep().tobytes()
        pause_samples = int(self.PAUSE_SECS * self.SAMPLE_RATE)
        self._pause = np.zeros(pause_samples, dtype=np.float32).tobytes()
        # Stream is opened lazily on first start() so a startup-only
        # tooling mode that never plays the tone doesn't pay for it.
        self._stream = None

    def _generate_beep(self) -> np.ndarray:
        n = int(self.BEEP_SECS * self.SAMPLE_RATE)
        t = np.linspace(0, self.BEEP_SECS, n, dtype=np.float32)
        wave = (self.AMPLITUDE * np.sin(2 * np.pi * self.FREQ * t)).astype(np.float32)
        # Smooth fade-in / fade-out to avoid clicks
        fade = min(200, n // 4)
        wave[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
        wave[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
        return wave

    def _ensure_stream(self) -> None:
        if self._stream is not None:
            return
        kwargs = dict(
            format=pyaudio.paFloat32,
            channels=1,
            rate=self.SAMPLE_RATE,
            output=True,
        )
        if self._output_device_index >= 0:
            kwargs["output_device_index"] = self._output_device_index
        self._stream = self._pa.open(**kwargs)

    def _play_loop(self):
        try:
            while not self._stop_event.is_set():
                self._stream.write(self._beep)
                if self._stop_event.is_set():
                    break
                self._stream.write(self._pause)
        except Exception as e:
            log.debug(f"Thinking-sound write failed: {e}")

    def start(self):
        self._ensure_stream()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._play_loop, daemon=True)
        self._thread.start()
        log.debug("Thinking sound started.")

    def stop(self):
        # Only log when something was actually running. The main loop calls
        # `stop()` defensively at the top of every iteration (and at several
        # safety-net points per turn) — logging each one at INFO drowned out
        # the "Listening for wake word..." message at turn end.
        was_running = self._thread is not None
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=1.5)
            self._thread = None
        if was_running:
            log.debug("Thinking sound stopped.")

    def shutdown(self) -> None:
        """Close the persistent stream. Call once at app shutdown."""
        self.stop()
        if self._stream is not None:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

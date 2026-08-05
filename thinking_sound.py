"""
Background ambient bed played while waiting on the LLM.

Previously this pulsed a 220 Hz sine on/off roughly twice a second. A
periodic beep is the one thing the ear refuses to tune out, so it read as
nagging rather than reassuring. It now plays a continuous low-level
ambient bed (see `ambient_bed.py`) that fades in and out, so the user
perceives "Maya is still with me" without being pecked at.

The PyAudio output stream is opened once and reused across turns. Each
`start()` re-opening a stream used to cost 150-300 ms before anything was
audible, which the user perceived as the cue lagging behind them.
"""
from __future__ import annotations

import logging
import threading

import numpy as np
import pyaudio

from ambient_bed import SAMPLE_RATE, build_bed

log = logging.getLogger("maya-client")


class ThinkingSound:
    """Plays a soft looping ambient bed in a background thread."""

    SAMPLE_RATE = SAMPLE_RATE

    # Written per iteration. 512 samples = 32 ms, so `stop()` takes effect
    # within roughly one block and the bed never talks over Maya's reply.
    BLOCK = 512

    # Envelope times. The fade-in is slow enough that the bed seems to
    # emerge from the room rather than switch on; the fade-out is quick so
    # it is gone before the first word of the reply.
    FADE_IN_SECS = 0.35
    FADE_OUT_SECS = 0.12

    def __init__(self, pa: pyaudio.PyAudio, output_device_index: int = -1):
        self._pa = pa
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._output_device_index = output_device_index
        # Built once — the bed never changes.
        self._bed = build_bed(sample_rate=self.SAMPLE_RATE)
        self._fade_in_blocks = max(
            1, int(self.FADE_IN_SECS * self.SAMPLE_RATE / self.BLOCK)
        )
        self._fade_out_blocks = max(
            1, int(self.FADE_OUT_SECS * self.SAMPLE_RATE / self.BLOCK)
        )
        # Stream is opened lazily on first start() so a tooling mode that
        # never plays the cue doesn't pay for it.
        self._stream = None

    # ------------------------------------------------------------------ #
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

    def _write_faded(self, block: np.ndarray, start_gain: float, end_gain: float):
        ramp = np.linspace(start_gain, end_gain, block.size, dtype=np.float32)
        self._stream.write((block * ramp).tobytes())

    def _play_loop(self):
        """Fade in, loop the bed, fade out on stop."""
        bed = self._bed
        n = bed.size
        pos = 0
        block_idx = 0
        try:
            while not self._stop_event.is_set():
                # Wrap around the loop point without allocating on the
                # common path.
                if pos + self.BLOCK <= n:
                    block = bed[pos : pos + self.BLOCK]
                    pos += self.BLOCK
                else:
                    tail = bed[pos:]
                    head = bed[: self.BLOCK - tail.size]
                    block = np.concatenate((tail, head))
                    pos = head.size

                if block_idx < self._fade_in_blocks:
                    g0 = block_idx / self._fade_in_blocks
                    g1 = (block_idx + 1) / self._fade_in_blocks
                    self._write_faded(block, g0, min(1.0, g1))
                else:
                    self._stream.write(block.tobytes())
                block_idx += 1

            # Fade out rather than cutting, so stopping doesn't click.
            gain = 1.0 if block_idx >= self._fade_in_blocks else (
                block_idx / self._fade_in_blocks
            )
            step = gain / self._fade_out_blocks
            for _ in range(self._fade_out_blocks):
                if pos + self.BLOCK > n:
                    pos = 0
                block = bed[pos : pos + self.BLOCK]
                pos += self.BLOCK
                self._write_faded(block, gain, max(0.0, gain - step))
                gain = max(0.0, gain - step)
        except Exception as e:
            log.debug(f"Ambient-bed write failed: {e}")

    # ------------------------------------------------------------------ #
    def start(self):
        if self._thread is not None:
            return  # already running — start() is called defensively
        self._ensure_stream()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._play_loop, daemon=True)
        self._thread.start()
        log.debug("Ambient bed started.")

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
            log.debug("Ambient bed stopped.")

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

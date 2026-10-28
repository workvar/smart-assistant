"""
Short acknowledgment cue played the moment a wake-word is detected.

Instead of a TTS phrase we play a soft two-note tone — a gentle ascending
pair of pure sine "boops" (like Alexa's "I'm listening" sound) rather than
the old rising whistle. This keeps the gap between wake-word detection and
recording-start tiny, which matters on slower hardware like a Raspberry Pi
where Piper's subprocess startup + speech playback can add 1-2 s of latency.

Why two soft sine notes instead of a frequency sweep: a continuous sweep
reads as a piercing "whistle", whereas discrete notes at musical pitches
with a smooth bell (Hann) envelope sound warm, quiet, and unobtrusive.

The tone is generated once at startup, then played from a daemon thread
so the main loop can begin recording immediately.
"""

from __future__ import annotations

import logging
import threading

import numpy as np
import pyaudio

log = logging.getLogger("maya-client")


class WakeCue:
    """Plays a subtle two-note acknowledgment tone, non-blocking."""

    SAMPLE_RATE = 22050
    # Two soft notes, a gentle ascending pair (C5 → E5). Lower and quieter
    # than the old 880→1320 Hz sweep so it whispers "I'm listening" rather
    # than whistling. Pure sines + a full Hann envelope = no click, no
    # piercing edge.
    NOTE_FREQS = (523.25, 659.25)   # Hz — C5, E5
    NOTE_DURATION = 0.075           # seconds per note
    GAP_DURATION = 0.02             # seconds of silence between notes
    # Softer than the old 0.25 — subtle is the point.
    AMPLITUDE = 0.16

    def __init__(self, pa: pyaudio.PyAudio, output_device_index: int = -1):
        self._pa = pa
        self._output_device_index = output_device_index
        self._buffer = self._build_cue().tobytes()

    def _build_note(self, freq: float) -> np.ndarray:
        """One pure-sine note shaped by a Hann window for a soft bell tone."""
        n = int(self.NOTE_DURATION * self.SAMPLE_RATE)
        t = np.arange(n, dtype=np.float32) / self.SAMPLE_RATE
        tone = np.sin(2 * np.pi * freq * t).astype(np.float32)
        # Full Hann window: ramps up and back down smoothly, so there's no
        # hard attack (which is what makes a tone sound like a beep/whistle).
        envelope = np.hanning(n).astype(np.float32)
        return self.AMPLITUDE * tone * envelope

    def _build_cue(self) -> np.ndarray:
        """Concatenate the ascending notes with a short gap between them."""
        gap = np.zeros(int(self.GAP_DURATION * self.SAMPLE_RATE), dtype=np.float32)
        segments: list[np.ndarray] = []
        for i, freq in enumerate(self.NOTE_FREQS):
            if i > 0:
                segments.append(gap)
            segments.append(self._build_note(freq))
        return np.concatenate(segments)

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

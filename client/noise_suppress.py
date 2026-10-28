"""
Lightweight background-noise reduction for the recorder.

Two stages, designed to run on a Pi-class CPU:

  1. **High-pass filter** (~80 Hz) per chunk — kills DC offset, fan
     rumble, AC hum, and breath thumps. Cheap (Butterworth biquad) and
     safe to apply to every chunk including the streaming path.

  2. **Adaptive spectral gate** on the full clip — once the recording
     ends, run `noisereduce` (if installed) using the leading silence
     of the clip as the noise profile. Big quality jump for Whisper.
     Falls back to a no-op when the library is missing, so this stage
     is optional.

Both stages preserve the int16 mono PCM format the rest of the pipeline
expects — drop-in callable from anywhere `bytes -> bytes`.
"""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np

log = logging.getLogger("maya-client")

try:
    from scipy.signal import butter, sosfilt, sosfilt_zi
    _SCIPY_OK = True
except ImportError:  # pragma: no cover - scipy is in requirements.txt
    _SCIPY_OK = False

try:
    import noisereduce as nr  # type: ignore
    _NR_OK = True
except ImportError:
    _NR_OK = False


class NoiseSuppressor:
    """High-pass + optional spectral-gate noise reduction.

    Designed to be reused across many recordings — instantiate once and
    call `reduce_chunk()` on each captured chunk for streaming, or
    `reduce_full()` on the whole clip before saving.
    """

    # Frequencies below this are mostly noise (HVAC, fans, bumps, breath
    # thumps) and contain almost no speech energy in the receptionist
    # use case where the speaker is close to the mic.
    HPF_CUTOFF_HZ = 80
    HPF_ORDER = 4

    # Estimate the ambient noise from the first this-many seconds of the
    # clip (silence before/around the user's first word). 0.4 s is the
    # sweet spot — long enough to be statistically meaningful, short
    # enough that the user's first word usually isn't in it.
    NOISE_PROFILE_SECONDS = 0.4

    # Tunable strength for noisereduce (0.0–1.0). 0.85 is aggressive
    # but keeps speech clarity intact in most rooms.
    NR_STATIONARY_STRENGTH = 0.85

    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        self._sos = None
        self._zi = None  # streaming HPF state, reset each new recording
        if _SCIPY_OK:
            self._sos = butter(
                self.HPF_ORDER,
                self.HPF_CUTOFF_HZ,
                btype="highpass",
                fs=sample_rate,
                output="sos",
            )
        else:
            log.warning(
                "scipy not available — high-pass noise filter disabled."
            )
        if not _NR_OK:
            log.info(
                "noisereduce not installed — spectral noise gate disabled. "
                "Install with: pip install noisereduce"
            )

    # ------------------------------------------------------------------
    # streaming-friendly: per-chunk, stateful filter
    # ------------------------------------------------------------------
    def reset_stream(self) -> None:
        """Reset the streaming HPF state at the start of each recording."""
        if self._sos is not None:
            self._zi = sosfilt_zi(self._sos)

    def reduce_chunk(self, data: bytes) -> bytes:
        """Apply the high-pass filter to one chunk of int16 PCM.

        Stateful so consecutive chunks are filtered as if they were a
        single stream — no clicks at chunk boundaries. Call
        `reset_stream()` at the start of each new recording.
        """
        if self._sos is None or not data:
            return data
        samples = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        if self._zi is None:
            self._zi = sosfilt_zi(self._sos)
        filtered, self._zi = sosfilt(self._sos, samples, zi=self._zi)
        out = np.clip(filtered, -32768, 32767).astype(np.int16)
        return out.tobytes()

    # ------------------------------------------------------------------
    # full-clip: heavier but better quality
    # ------------------------------------------------------------------
    def reduce_full(self, data: bytes) -> bytes:
        """Apply HPF + spectral noise gate to a complete clip.

        The first `NOISE_PROFILE_SECONDS` of audio is used as the noise
        profile — that's normally the room tone before the user speaks.
        Returns the cleaned int16 PCM bytes. If neither scipy nor
        noisereduce is available, returns the input unchanged.
        """
        if not data:
            return data
        samples = np.frombuffer(data, dtype=np.int16).astype(np.float32)

        # 1. High-pass filter (one-shot, no state needed for full clip).
        if self._sos is not None:
            samples = sosfilt(self._sos, samples).astype(np.float32)

        # 2. Spectral noise gate using the leading silence as profile.
        if _NR_OK:
            try:
                profile_samples = int(self.NOISE_PROFILE_SECONDS * self.sample_rate)
                noise_clip = (
                    samples[:profile_samples]
                    if len(samples) > profile_samples * 2
                    else None
                )
                samples = nr.reduce_noise(
                    y=samples,
                    sr=self.sample_rate,
                    y_noise=noise_clip,
                    stationary=True,
                    prop_decrease=self.NR_STATIONARY_STRENGTH,
                ).astype(np.float32)
            except Exception as e:
                log.warning(f"noisereduce failed: {e} — returning HPF-only audio.")

        return np.clip(samples, -32768, 32767).astype(np.int16).tobytes()

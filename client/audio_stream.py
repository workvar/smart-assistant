"""
Microphone stream wrapper with automatic sample-rate fallback + resampling.

openWakeWord and Whisper both require 16 kHz mono int16 audio, but many USB
microphones (and the ALSA default device on Linux) refuse to capture at 16 kHz
and only support 44.1/48 kHz. This wrapper opens the device at a rate it
actually supports and resamples each read down to the rate the pipeline wants.

Public API mirrors `pyaudio.Stream` enough for `client.py` to use it
transparently: read(), stop_stream(), close().
"""

import logging
from math import gcd
from typing import Optional

import numpy as np
import pyaudio

# scipy.signal.resample_poly is only needed when the mic refuses our
# target sample rate. Importing scipy at module top adds hundreds of
# milliseconds to Pi cold-start; keep it lazy so the common case
# (mic supports 16 kHz natively) pays nothing.
_resample_poly = None  # populated by _load_resampler() on first need

log = logging.getLogger("maya-client")


def _load_resampler():
    """Import scipy.signal.resample_poly on demand. Cached for reuse."""
    global _resample_poly
    if _resample_poly is None:
        from scipy.signal import resample_poly  # type: ignore
        _resample_poly = resample_poly
    return _resample_poly

# Rates we'll try if the device rejects the requested one. Ordered from most
# common-on-USB-mics to least.
FALLBACK_RATES = [48000, 44100, 32000, 22050, 16000, 8000]


class MicrophoneStream:
    def __init__(
        self,
        pa: pyaudio.PyAudio,
        target_rate: int,
        channels: int,
        chunk_size: int,
        device_index: int,
    ):
        self.pa = pa
        self.target_rate = target_rate
        self.channels = channels
        self.target_chunk = chunk_size  # in target-rate frames
        self.device_index = device_index

        self.capture_rate, self._stream = self._open_with_fallback()
        if self.capture_rate != self.target_rate:
            log.info(
                f"Mic opened at {self.capture_rate} Hz; resampling to "
                f"{self.target_rate} Hz for the pipeline."
            )
            # Eagerly load scipy now that we know we'll need it on every
            # read(). Hides the import cost behind device-open latency.
            _load_resampler()

        g = gcd(self.capture_rate, self.target_rate)
        self._up = self.target_rate // g
        self._down = self.capture_rate // g

    # ------------------------------------------------------------------ #
    # opening
    # ------------------------------------------------------------------ #
    def _try_open(self, rate: int) -> Optional[pyaudio.Stream]:
        kwargs = dict(
            rate=rate,
            channels=self.channels,
            format=pyaudio.paInt16,
            input=True,
            frames_per_buffer=int(round(self.target_chunk * rate / self.target_rate)),
        )
        if self.device_index >= 0:
            kwargs["input_device_index"] = self.device_index
        try:
            return self.pa.open(**kwargs)
        except OSError as e:
            log.debug(f"open at {rate} Hz failed: {e}")
            return None

    def _open_with_fallback(self):
        s = self._try_open(self.target_rate)
        if s is not None:
            return self.target_rate, s

        log.warning(
            f"Device does not support {self.target_rate} Hz capture; "
            "trying fallback rates."
        )
        for r in FALLBACK_RATES:
            if r == self.target_rate:
                continue
            s = self._try_open(r)
            if s is not None:
                return r, s

        raise OSError(
            f"Could not open audio device (index={self.device_index}) at any "
            f"of {[self.target_rate] + FALLBACK_RATES} Hz. "
            "Run: python client.py --list-devices"
        )

    # ------------------------------------------------------------------ #
    # pyaudio.Stream-compatible API
    # ------------------------------------------------------------------ #
    def read(self, num_frames: int, exception_on_overflow: bool = True) -> bytes:
        """Read `num_frames` frames at the *target* rate. Returns int16 PCM bytes."""
        capture_frames = int(round(num_frames * self.capture_rate / self.target_rate))
        raw = self._stream.read(
            capture_frames, exception_on_overflow=exception_on_overflow
        )

        if self.capture_rate == self.target_rate:
            return raw

        samples = np.frombuffer(raw, dtype=np.int16)
        resample_poly = _load_resampler()  # cached after first call
        resampled = resample_poly(samples.astype(np.float32), self._up, self._down)

        # openWakeWord expects exactly num_frames samples per call; trim/pad.
        if len(resampled) > num_frames:
            resampled = resampled[:num_frames]
        elif len(resampled) < num_frames:
            resampled = np.pad(resampled, (0, num_frames - len(resampled)))

        return np.clip(resampled, -32768, 32767).astype(np.int16).tobytes()

    def stop_stream(self):
        self._stream.stop_stream()

    def close(self):
        self._stream.close()

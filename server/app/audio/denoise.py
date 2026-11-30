"""Noise reduction front end: high-pass plus a pluggable denoiser."""
from __future__ import annotations

import logging
from typing import Protocol

import numpy as np

from .filters import HighPass
from .spectral_denoiser import SpectralDenoiser

log = logging.getLogger("smart_assistant.audio")


class Denoiser(Protocol):
    name: str

    def process(self, pcm: np.ndarray) -> np.ndarray: ...


class Passthrough:
    name = "none"

    def process(self, pcm: np.ndarray) -> np.ndarray:
        return pcm


class RNNoiseDenoiser:
    """Adapter for the optional `pyrnnoise` package (48 kHz internally)."""

    name = "rnnoise"

    def __init__(self) -> None:
        from pyrnnoise import RNNoise  # type: ignore[import-not-found]

        self._rn = RNNoise(sample_rate=16000)

    def process(self, pcm: np.ndarray) -> np.ndarray:
        frames = [frame for _, frame in self._rn.denoise_chunk(pcm[np.newaxis, :])]
        if not frames:
            return np.zeros_like(pcm)
        out = np.concatenate([np.asarray(f).reshape(-1) for f in frames])
        if len(out) < len(pcm):
            out = np.concatenate([np.zeros(len(pcm) - len(out), out.dtype), out])
        return out[-len(pcm):].astype(np.int16)


def make_denoiser(name: str, strength: float = 1.0) -> Denoiser:
    if name == "spectral":
        return SpectralDenoiser(strength=strength)
    if name == "rnnoise":
        try:
            return RNNoiseDenoiser()
        except Exception as exc:  # noqa: BLE001
            log.warning("rnnoise unavailable (%s); using spectral", exc)
            return SpectralDenoiser(strength=strength)
    return Passthrough()


class FrontEnd:
    """High-pass then denoise. Rebuilt when settings change."""

    def __init__(self, denoiser: str, strength: float, highpass_hz: float):
        self.signature = (denoiser, strength, highpass_hz)
        self.highpass = HighPass(highpass_hz)
        self.denoiser = make_denoiser(denoiser, strength)

    def process(self, pcm: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Return (filtered, cleaned): filtered is high-passed only."""
        filtered = self.highpass.process(pcm)
        return filtered, self.denoiser.process(filtered)

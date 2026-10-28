"""
Audio augmentation for wake-word training data.

Why this exists: the previous trainer learned from clean TTS recorded
straight to a file. The Pi hears something quite different — a voice two
metres away, in a room with reflections, over a fan, at whatever level the
speaker happened to use, through a cheap microphone. A model trained only on
clean audio has never seen that, so its scores collapse in the real room and
the threshold has to be dropped until false positives creep in.

Augmentation closes that gap by making the training set look like the
deployment environment: varied level, varied distance (reverb), varied
background, varied speaking rate.

Everything here is numpy/scipy only — no torch, no audio libraries.
"""
from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16000


def _to_float(pcm: np.ndarray) -> np.ndarray:
    return pcm.astype(np.float32) / 32768.0


def _to_int16(x: np.ndarray) -> np.ndarray:
    return np.clip(x * 32768.0, -32768, 32767).astype(np.int16)


# --------------------------------------------------------------------- #
# individual effects
# --------------------------------------------------------------------- #
def apply_gain(pcm: np.ndarray, rng, low_db=-12.0, high_db=3.0) -> np.ndarray:
    """Random level change — models a visitor standing near or far."""
    gain = 10 ** (rng.uniform(low_db, high_db) / 20.0)
    return _to_int16(_to_float(pcm) * gain)


def time_shift(pcm: np.ndarray, rng, max_pad_secs=0.5) -> np.ndarray:
    """Pad silence before/after so the phrase isn't always frame-aligned.

    Without this the model can key off the phrase always starting at sample
    zero, which never happens in a live stream.
    """
    pre = int(rng.uniform(0.05, max_pad_secs) * SAMPLE_RATE)
    post = int(rng.uniform(0.05, max_pad_secs) * SAMPLE_RATE)
    return np.concatenate(
        [np.zeros(pre, dtype=np.int16), pcm, np.zeros(post, dtype=np.int16)]
    )


def speed_perturb(pcm: np.ndarray, rng, low=0.9, high=1.1) -> np.ndarray:
    """Resample to change rate and pitch together — cheap speaker variety."""
    factor = rng.uniform(low, high)
    n_out = max(1, int(len(pcm) / factor))
    idx = np.linspace(0, len(pcm) - 1, n_out)
    return np.interp(idx, np.arange(len(pcm)), pcm.astype(np.float32)).astype(np.int16)


def synth_rir(rng, sample_rate=SAMPLE_RATE) -> np.ndarray:
    """Synthetic room impulse response: exponentially decaying noise.

    Not a physically accurate room model, but it reproduces the property
    that matters here — energy smeared over tens of milliseconds — which is
    what distinguishes a voice across a foyer from a voice on a headset.
    """
    rt60 = rng.uniform(0.15, 0.6)  # seconds
    n = int(rt60 * sample_rate)
    decay = np.exp(-6.9 * np.arange(n) / n)  # -60 dB over the length
    rir = rng.standard_normal(n).astype(np.float32) * decay
    rir[0] = 1.0  # direct path
    return rir / np.abs(rir).sum()


def apply_reverb(pcm: np.ndarray, rng) -> np.ndarray:
    """Convolve with a synthetic RIR to simulate room distance."""
    rir = synth_rir(rng)
    wet = np.convolve(_to_float(pcm), rir, mode="full")[: len(pcm)]
    mix = rng.uniform(0.3, 0.9)
    dry = _to_float(pcm)
    return _to_int16((1 - mix) * dry + mix * wet * (np.abs(dry).max() / (np.abs(wet).max() + 1e-9)))


def mix_background(pcm: np.ndarray, bg: np.ndarray, rng, snr_db_range=(3.0, 20.0)):
    """Mix background audio under the sample at a random SNR."""
    if bg is None or len(bg) == 0:
        return pcm
    # Tile or crop the background to match length.
    if len(bg) < len(pcm):
        reps = int(np.ceil(len(pcm) / len(bg)))
        bg = np.tile(bg, reps)
    start = rng.integers(0, max(1, len(bg) - len(pcm)))
    bg = bg[start : start + len(pcm)]

    sig = _to_float(pcm)
    noise = _to_float(bg)
    sig_p = float(np.mean(sig ** 2)) + 1e-12
    noise_p = float(np.mean(noise ** 2)) + 1e-12
    snr = rng.uniform(*snr_db_range)
    scale = np.sqrt(sig_p / (noise_p * (10 ** (snr / 10.0))))
    return _to_int16(sig + noise * scale)


# --------------------------------------------------------------------- #
# pipeline
# --------------------------------------------------------------------- #
def augment(pcm: np.ndarray, rng, backgrounds: list | None = None) -> np.ndarray:
    """Apply a random subset of effects. Order matters: speed, then room,
    then background, then level — the same order the real signal chain
    applies them."""
    out = pcm
    if rng.random() < 0.6:
        out = speed_perturb(out, rng)
    if rng.random() < 0.7:
        out = apply_reverb(out, rng)
    out = time_shift(out, rng)
    if backgrounds and rng.random() < 0.8:
        bg = backgrounds[rng.integers(0, len(backgrounds))]
        out = mix_background(out, bg, rng)
    out = apply_gain(out, rng)
    return out


def augment_many(pcm: np.ndarray, rng, count: int, backgrounds=None) -> list:
    """Return `count` augmented variants of one source clip."""
    return [augment(pcm, rng, backgrounds) for _ in range(count)]

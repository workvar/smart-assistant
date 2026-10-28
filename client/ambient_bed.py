"""
Synthesis of the seamless ambient "waiting" bed.

Pure numpy, no audio I/O — kept separate from `thinking_sound.py` so the
signal can be unit-tested or auditioned without opening a PyAudio stream.

Design notes:
  * The old wait cue was a 220 Hz sine pulsing every 0.53 s. Rhythmic,
    periodic sounds are exactly what the ear locks onto, which is why it
    read as irritating rather than ambient. This replaces it with a
    continuous bed: low-passed noise plus a quiet drone, with a slow
    amplitude drift so it breathes instead of sitting as flat hiss.
  * The buffer is built to loop seamlessly. The drone frequency is chosen
    so a whole number of cycles fits the loop exactly, and the noise layer
    is crossfaded head-to-tail, so repeating it produces no seam click.
"""
from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16000
LOOP_SECONDS = 2.0

# Overall level of the bed. Deliberately low — this should sit under the
# room, noticeable only by its absence when it stops.
NOISE_LEVEL = 0.030
DRONE_LEVEL = 0.018

# Drone pitch. 110 Hz gives exactly 220 cycles in a 2.0 s loop, so the
# waveform meets itself with no discontinuity at the loop point.
DRONE_HZ = 110.0

# One-pole low-pass coefficient applied to the noise. Lower = darker.
# 0.04 rolls off well below 1 kHz, leaving a soft "air" rather than hiss.
NOISE_LPF = 0.04

# Depth and rate of the slow amplitude drift, as a fraction of full level.
DRIFT_DEPTH = 0.25
DRIFT_HZ = 0.5  # 1 whole cycle per 2 s loop — also seamless


def _lowpass(x: np.ndarray, alpha: float) -> np.ndarray:
    """One-pole IIR low-pass. Vectorised via cumulative recurrence."""
    out = np.empty_like(x)
    acc = 0.0
    for i in range(x.size):
        acc += alpha * (x[i] - acc)
        out[i] = acc
    return out


def _crossfade_loop(x: np.ndarray, fade: int) -> np.ndarray:
    """Make `x` loop seamlessly by blending its tail back over its head."""
    if fade <= 0 or fade * 2 >= x.size:
        return x
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
    head = x[:fade].copy()
    tail = x[-fade:]
    x = x[:-fade].copy()
    x[:fade] = head * ramp + tail * (1.0 - ramp)
    return x


def _snap_to_loop(freq: float, n: int, sample_rate: int) -> float:
    """Nearest frequency completing a whole number of cycles in `n` samples.

    Any periodic layer whose frequency is not an exact multiple of the loop
    fundamental will step discontinuously at the loop point, which is heard
    as a click once per repeat. Snapping guarantees phase continuity instead
    of relying on the numbers happening to line up.
    """
    f0 = sample_rate / n
    return max(f0, round(freq / f0) * f0)


def build_bed(
    sample_rate: int = SAMPLE_RATE,
    seconds: float = LOOP_SECONDS,
    seed: int = 7,
) -> np.ndarray:
    """Return a float32 mono buffer that can be looped without clicks."""
    n = int(sample_rate * seconds)
    rng = np.random.default_rng(seed)

    # --- noise layer: white -> low-passed -> normalised -> loop-safe ---
    noise = rng.standard_normal(n).astype(np.float32)
    noise = _lowpass(noise, NOISE_LPF)
    peak = float(np.max(np.abs(noise))) or 1.0
    noise = (noise / peak) * NOISE_LEVEL
    noise = _crossfade_loop(noise, fade=int(0.25 * sample_rate))

    # The crossfade shortens the buffer, so the tonal layers below are built
    # against the FINAL length — and their frequencies snapped to it.
    n_final = noise.size
    t = np.arange(n_final, dtype=np.float32) / sample_rate
    drone_hz = _snap_to_loop(DRONE_HZ, n_final, sample_rate)
    drift_hz = _snap_to_loop(DRIFT_HZ, n_final, sample_rate)

    drone = DRONE_LEVEL * np.sin(2 * np.pi * drone_hz * t).astype(np.float32)
    # A quiet fifth above adds warmth without adding beating.
    drone += (DRONE_LEVEL * 0.4) * np.sin(
        2 * np.pi * _snap_to_loop(drone_hz * 1.5, n_final, sample_rate) * t
    )

    bed = noise + drone

    # --- slow drift so the bed breathes rather than sitting static ---
    drift = 1.0 - DRIFT_DEPTH + DRIFT_DEPTH * (
        0.5 + 0.5 * np.sin(2 * np.pi * drift_hz * t).astype(np.float32)
    )
    return (bed * drift).astype(np.float32)

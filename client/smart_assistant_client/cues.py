"""Short earcons synthesised locally (no files, instant playback)."""
from __future__ import annotations

import numpy as np


def _tone(rate: int, freqs: list[tuple[float, float]], gain: float = 0.25) -> bytes:
    """Concatenate (frequency, seconds) segments with soft edges."""
    parts = []
    for freq, seconds in freqs:
        n = int(rate * seconds)
        t = np.arange(n) / rate
        wave = np.sin(2 * np.pi * freq * t) if freq > 0 else np.zeros(n)
        fade = min(n // 4, int(rate * 0.01))
        if fade:
            env = np.ones(n)
            env[:fade] = np.linspace(0, 1, fade)
            env[-fade:] = np.linspace(1, 0, fade)
            wave *= env
        parts.append(wave)
    pcm = np.concatenate(parts) * gain
    return (pcm * 32767).astype(np.int16).tobytes()


def build_cues(rate: int) -> dict[str, bytes]:
    return {
        "wake": _tone(rate, [(880, 0.06), (1320, 0.08)]),
        "listen_end": _tone(rate, [(1320, 0.05), (880, 0.07)], 0.18),
        "stop_ack": _tone(rate, [(660, 0.08)], 0.18),
        "error": _tone(rate, [(330, 0.12), (0, 0.04), (262, 0.18)]),
        "record_start": _tone(rate, [(1000, 0.12)]),
        "sample_ok": _tone(rate, [(784, 0.07), (1047, 0.12)]),
        "sample_bad": _tone(rate, [(392, 0.1), (0, 0.03), (392, 0.16)]),
    }

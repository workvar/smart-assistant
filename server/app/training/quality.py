"""Check a training sample the moment it arrives, so bad takes are redone.

Measures length, level, clipping, signal-to-noise and how much of the clip is
speech. Positive samples are also transcribed and must sound like a wake
phrase; negatives must not.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from ..audio.pcm import SAMPLE_RATE

FRAME = 320  # 20 ms


@dataclass
class QualityReport:
    accepted: bool
    reasons: list[str] = field(default_factory=list)   # why it was rejected
    warnings: list[str] = field(default_factory=list)  # accepted, but worth knowing
    metrics: dict = field(default_factory=dict)
    transcript: str = ""


def measure(pcm: np.ndarray) -> dict:
    x = pcm.astype(np.float32)
    n = len(x) // FRAME
    frames = x[: n * FRAME].reshape(n, FRAME) if n else np.zeros((1, FRAME), np.float32)
    frame_db = 20 * np.log10(np.sqrt(np.mean(frames ** 2, axis=1)) / 32768 + 1e-6)
    floor = float(np.percentile(frame_db, 10))
    loud = float(np.percentile(frame_db, 95))
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    return {
        "duration_s": round(len(pcm) / SAMPLE_RATE, 2),
        "peak_dbfs": round(20 * np.log10(peak / 32768 + 1e-6), 1),
        "clipped_pct": round(100 * float(np.mean(np.abs(x) >= 32000)) if x.size else 0.0, 2),
        "noise_floor_dbfs": round(floor, 1),
        "snr_db": round(loud - floor, 1),
        "speech_s": round(float(np.sum(frame_db > floor + 10)) * FRAME / SAMPLE_RATE, 2),
    }


def assess(pcm: np.ndarray, kind: str, phrase_score: Optional[float] = None,
           transcript: str = "") -> QualityReport:
    m = measure(pcm)
    reasons: list[str] = []
    warnings: list[str] = []

    if m["clipped_pct"] > 0.5:
        reasons.append("too loud, the audio is clipping; step back or lower mic gain")
    if kind == "background":
        if m["duration_s"] < 2.0:
            reasons.append("record at least 2 seconds of room sound")
    else:
        if m["peak_dbfs"] < -35:
            reasons.append("too quiet; speak up or move closer")
        if m["speech_s"] < 0.3:
            reasons.append("no speech detected")
        if m["snr_db"] < 8:
            warnings.append("noisy recording; it still helps, but quieter takes help more")

    if kind == "positive":
        if m["speech_s"] > 3.5:
            reasons.append("too long; say just the wake phrase")
        if phrase_score is not None and phrase_score < 0.55 and m["speech_s"] >= 0.3:
            reasons.append(f'did not sound like the wake phrase (heard "{transcript or "nothing"}")')
        elif phrase_score is not None and phrase_score < 0.7:
            warnings.append(f'unclear pronunciation (heard "{transcript}")')
    if kind == "negative" and phrase_score is not None and phrase_score >= 0.8:
        reasons.append("this sounds like the wake phrase; record it as a positive instead")

    m["phrase_score"] = None if phrase_score is None else round(phrase_score, 2)
    return QualityReport(not reasons, reasons, warnings, m, transcript)

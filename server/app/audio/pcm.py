"""PCM helpers: conversion, levels, WAV encode/decode and resampling."""
from __future__ import annotations

import io
import wave
from math import gcd

import numpy as np

SAMPLE_RATE = 16000
FRAME_SAMPLES = 512  # 32 ms, the Silero VAD frame size
FRAME_MS = FRAME_SAMPLES * 1000 / SAMPLE_RATE


def bytes_to_int16(data: bytes) -> np.ndarray:
    return np.frombuffer(data, dtype=np.int16)


def int16_to_float(pcm: np.ndarray) -> np.ndarray:
    return pcm.astype(np.float32) / 32768.0


def float_to_int16(x: np.ndarray) -> np.ndarray:
    return (np.clip(x, -1.0, 1.0) * 32767.0).astype(np.int16)


def rms(pcm: np.ndarray) -> float:
    if pcm.size == 0:
        return 0.0
    x = pcm.astype(np.float32)
    return float(np.sqrt(np.mean(x * x)))


def dbfs(pcm: np.ndarray) -> float:
    """Level relative to full scale; silence floors at -100 dBFS."""
    value = rms(pcm)
    return -100.0 if value < 1e-3 else float(20 * np.log10(value / 32768.0))


def peak(pcm: np.ndarray) -> int:
    return int(np.max(np.abs(pcm.astype(np.int32)))) if pcm.size else 0


def to_wav_bytes(pcm: np.ndarray, rate: int = SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.astype(np.int16).tobytes())
    return buf.getvalue()


def resample(pcm: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or pcm.size == 0:
        return pcm
    from scipy.signal import resample_poly

    g = gcd(src, dst)
    out = resample_poly(pcm.astype(np.float32), dst // g, src // g)
    return np.clip(out, -32768, 32767).astype(np.int16)


def decode_audio_file(data: bytes) -> np.ndarray:
    """Decode WAV (any rate, mono or stereo, int16/float) to 16 kHz int16.

    Other containers (webm, mp3, m4a) are decoded with ffmpeg when present.
    """
    try:
        return _decode_wav(data)
    except (wave.Error, EOFError, ValueError):
        return _decode_ffmpeg(data)


def _decode_wav(data: bytes) -> np.ndarray:
    from scipy.io import wavfile

    rate, arr = wavfile.read(io.BytesIO(data))
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    if np.issubdtype(arr.dtype, np.floating):
        arr = float_to_int16(arr.astype(np.float32))
    elif arr.dtype == np.int32:
        arr = (arr >> 16).astype(np.int16)
    elif arr.dtype == np.uint8:
        arr = ((arr.astype(np.int16) - 128) << 8).astype(np.int16)
    else:
        arr = arr.astype(np.int16)
    return resample(arr, int(rate), SAMPLE_RATE)


def _decode_ffmpeg(data: bytes) -> np.ndarray:
    import shutil
    import subprocess

    exe = shutil.which("ffmpeg")
    if not exe:
        raise ValueError("unsupported audio format (install ffmpeg for mp3/webm/m4a)")
    proc = subprocess.run(
        [exe, "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
         "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1"],
        input=data, capture_output=True, timeout=60, check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise ValueError(f"could not decode audio: {proc.stderr.decode()[:200]}")
    return np.frombuffer(proc.stdout, dtype=np.int16).copy()

"""
Streaming server-side TTS — dual engine.

Routes by language, same rules as `tts.py`:
  * English (no Devanagari) → Kokoro 82M ONNX. CPU-fast, natural prosody.
  * Hindi (Devanagari) → Piper hi_IN voice subprocess.

Output contract: yields raw int16 mono PCM at SAMPLE_RATE (22050 Hz).
The WebSocket layer announces this rate once in `audio_start`. Both
engines are normalised to 22050 Hz before being chunked, so a single
response that mixes English + Hindi sentences plays back without the
Pi having to re-negotiate sample rate.
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
from math import gcd
from pathlib import Path
from typing import Iterator, Optional

import numpy as np

log = logging.getLogger("maya-server")

# Pi-side playback rate (Piper en/hi voices use this; Kokoro is resampled to it).
SAMPLE_RATE = 22050
CHANNELS = 1
SAMPLE_WIDTH = 2  # int16

# 40 ms of audio per chunk = 22050 * 0.04 * 2 ≈ 1764 bytes. Small enough
# to start playback fast, large enough to keep Pi syscall overhead low.
_CHUNK_BYTES = 1764

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")

# Piper (Hindi + English fallback)
_piper_bin: Optional[str] = None
_voice_en: Optional[str] = None
_voice_hi: Optional[str] = None

# Kokoro ONNX (preferred English engine)
_kokoro = None
_kokoro_voice = "af_heart"


def init(
    voice_path_en: str,
    voice_path_hi: str = "",
    kokoro_model: str = "",
    kokoro_voices: str = "",
    kokoro_voice_name: str = "af_heart",
) -> None:
    global _piper_bin, _voice_en, _voice_hi, _kokoro, _kokoro_voice

    _piper_bin = shutil.which("piper")
    if not _piper_bin:
        log.warning("[stream-tts] piper not on PATH — Hindi streaming disabled.")

    if voice_path_en and Path(voice_path_en).exists():
        _voice_en = voice_path_en

    if voice_path_hi and Path(voice_path_hi).exists():
        _voice_hi = voice_path_hi
        log.info(f"[stream-tts] Piper Hindi voice: {voice_path_hi}")

    if kokoro_model and kokoro_voices:
        try:
            from kokoro_onnx import Kokoro  # type: ignore
            mp, vp = Path(kokoro_model), Path(kokoro_voices)
            if mp.exists() and vp.exists():
                _kokoro = Kokoro(str(mp), str(vp))
                _kokoro_voice = kokoro_voice_name
                log.info(
                    f"[stream-tts] Kokoro English ready (voice={kokoro_voice_name})."
                )
            else:
                log.warning("[stream-tts] Kokoro model/voices file missing.")
        except Exception as e:
            log.warning(
                f"[stream-tts] Kokoro init failed ({e}) — English uses Piper."
            )


def is_available() -> bool:
    return _kokoro is not None or _voice_en is not None or _voice_hi is not None


def synthesize_stream(text: str) -> Iterator[bytes]:
    """Yield raw PCM (int16 mono @ SAMPLE_RATE) for `text`."""
    if not is_available() or not text.strip():
        return

    if _DEVANAGARI.search(text):
        yield from _stream_piper(text, _voice_hi or _voice_en)
        return

    if _kokoro is not None:
        yield from _stream_kokoro(text)
        return

    yield from _stream_piper(text, _voice_en)


# --------------------------------------------------------------------------
# back-end helpers
# --------------------------------------------------------------------------
def _stream_piper(text: str, voice_path: Optional[str]) -> Iterator[bytes]:
    if voice_path is None or _piper_bin is None:
        return
    proc = subprocess.Popen(
        [_piper_bin, "--model", voice_path, "--output-raw"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    )
    assert proc.stdin and proc.stdout
    try:
        proc.stdin.write(text.encode("utf-8"))
        proc.stdin.close()
        while True:
            chunk = proc.stdout.read(_CHUNK_BYTES)
            if not chunk:
                break
            yield chunk
    finally:
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _stream_kokoro(text: str) -> Iterator[bytes]:
    """Synthesise with Kokoro and chunk to PCM at SAMPLE_RATE.

    Kokoro is fast enough on CPU that we generate the whole sentence
    up-front and then push it out in 40 ms slices. The streaming layer
    above (streaming.py) flushes sentence-by-sentence so first-syllable
    latency stays low even without intra-sentence streaming.
    """
    try:
        samples, rate = _kokoro.create(
            text, voice=_kokoro_voice, speed=1.0, lang="en-us"
        )
    except Exception as e:
        log.warning(f"[stream-tts] Kokoro synth failed: {e}")
        return

    samples = np.asarray(samples, dtype=np.float32)
    rate = int(rate)
    if rate != SAMPLE_RATE:
        try:
            from scipy.signal import resample_poly  # type: ignore
            g = gcd(rate, SAMPLE_RATE)
            samples = resample_poly(samples, SAMPLE_RATE // g, rate // g).astype(
                np.float32
            )
        except Exception as e:
            log.warning(
                f"[stream-tts] resample {rate}->{SAMPLE_RATE} failed ({e}); "
                "yielding at native rate (Pi may sound off-pitch)."
            )

    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
    for i in range(0, len(pcm), _CHUNK_BYTES):
        yield pcm[i : i + _CHUNK_BYTES]

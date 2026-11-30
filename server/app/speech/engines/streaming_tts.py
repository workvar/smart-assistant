"""
Streaming server-side TTS, dual engine.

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

import asyncio
import logging
import re
import shutil
import subprocess
from math import gcd
from pathlib import Path
from typing import AsyncIterator, Iterator, Optional

import numpy as np

from . import kokoro_engine

log = logging.getLogger("smart_assistant.tts")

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


def init(
    voice_path_en: str,
    voice_path_hi: str = "",
    kokoro_model: str = "",
    kokoro_voices: str = "",
    kokoro_voice_name: str = "af_heart",
) -> None:
    """Discover Piper + Kokoro back ends. Kokoro is loaded via the
    shared `kokoro_engine` module so calling init() here after
    `tts.init()` is a near no-op (the model is already in memory).
    """
    global _piper_bin, _voice_en, _voice_hi

    _piper_bin = shutil.which("piper")
    if not _piper_bin:
        log.warning("[stream-tts] piper not on PATH, Hindi streaming disabled.")

    if voice_path_en and Path(voice_path_en).exists():
        _voice_en = voice_path_en

    if voice_path_hi and Path(voice_path_hi).exists():
        _voice_hi = voice_path_hi
        log.info(f"[stream-tts] Piper Hindi voice: {voice_path_hi}")

    # Reuses the shared Kokoro instance loaded by tts.py (or loads it
    # if streaming.init was first).
    kokoro_engine.init(kokoro_model, kokoro_voices, kokoro_voice_name)


def is_available() -> bool:
    return (
        kokoro_engine.is_available()
        or _voice_en is not None
        or _voice_hi is not None
    )


def synthesize_stream(text: str) -> Iterator[bytes]:
    """Yield raw PCM (int16 mono @ SAMPLE_RATE) for `text` synchronously.

    Used by callers that don't want async semantics. For the live
    websocket pipeline, prefer `synthesize_stream_async`, it pushes
    bytes onto the wire as Kokoro produces each chunk instead of
    waiting for the full sentence.
    """
    if not is_available() or not text.strip():
        return

    if _DEVANAGARI.search(text):
        yield from _stream_piper(text, _voice_hi or _voice_en)
        return

    if kokoro_engine.is_available():
        yield from _stream_kokoro(text)
        return

    yield from _stream_piper(text, _voice_en)


async def synthesize_stream_async(text: str) -> AsyncIterator[bytes]:
    """Async-iterate raw PCM (int16 mono @ SAMPLE_RATE) for `text`.

    English uses Kokoro's `create_stream()` so the first PCM bytes
    leave the function before the full sentence has been synthesised
   , meaningful win on first-audio latency for sentences > ~10
    words. Hindi runs the Piper subprocess but reads stdout in a
    worker thread so the event loop keeps draining.
    """
    if not is_available() or not text.strip():
        return

    if _DEVANAGARI.search(text):
        async for chunk in _stream_piper_async(text, _voice_hi or _voice_en):
            yield chunk
        return

    if kokoro_engine.is_available():
        async for chunk in _stream_kokoro_async(text):
            yield chunk
        return

    async for chunk in _stream_piper_async(text, _voice_en):
        yield chunk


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
    kokoro = kokoro_engine.get_instance()
    if kokoro is None:
        return
    try:
        samples, rate = kokoro.create(
            text, voice=kokoro_engine.get_voice_name(), speed=1.0, lang="en-us"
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


# --------------------------------------------------------------------------
# async streaming back-ends, used by the websocket flush path
# --------------------------------------------------------------------------
def _samples_to_pcm_chunks(samples, rate) -> list[bytes]:
    """Resample if needed, then slice into transport-sized PCM chunks."""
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
    return [pcm[i : i + _CHUNK_BYTES] for i in range(0, len(pcm), _CHUNK_BYTES)]


async def _stream_kokoro_async(text: str) -> AsyncIterator[bytes]:
    """Yield Kokoro PCM chunks as they're synthesised.

    `kokoro.create_stream` is itself an async generator that yields
    `(samples, sample_rate)` per internal chunk, one yield happens
    well before the whole sentence is done. Resample + slice happens
    chunk-by-chunk on a worker thread so we don't block the event loop.
    """
    kokoro = kokoro_engine.get_instance()
    if kokoro is None:
        return
    try:
        stream = kokoro.create_stream(
            text, voice=kokoro_engine.get_voice_name(), speed=1.0, lang="en-us"
        )
        async for samples, rate in stream:
            chunks = await asyncio.to_thread(_samples_to_pcm_chunks, samples, rate)
            for c in chunks:
                yield c
    except Exception as e:
        log.warning(f"[stream-tts] Kokoro async stream failed: {e}")


async def _stream_piper_async(
    text: str, voice_path: Optional[str]
) -> AsyncIterator[bytes]:
    """Read Piper's stdout in a worker thread so the event loop is free."""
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
            chunk = await asyncio.to_thread(proc.stdout.read, _CHUNK_BYTES)
            if not chunk:
                break
            yield chunk
    finally:
        try:
            await asyncio.to_thread(proc.wait, 5)
        except subprocess.TimeoutExpired:
            proc.kill()

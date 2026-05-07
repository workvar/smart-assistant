"""
Streaming server-side TTS.

Spawns Piper with `--output-raw` so we get raw PCM on stdout *as it
synthesises*, instead of waiting for a full WAV. The WebSocket layer
forwards each chunk down to the Pi, which plays it immediately —
turning the perceived latency from "wait for full reply" into "first
syllable ~200 ms after the LLM emits the first sentence".

One subprocess per sentence: keeps the contract simple (process exit
== sentence done) and Piper's startup cost is small on x86.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
from typing import Iterator

log = logging.getLogger("maya-server")

# Piper en_US-amy-medium and most popular voices are 22.05 kHz mono.
# We pin this so the Pi knows the playback rate without negotiating.
SAMPLE_RATE = 22050
CHANNELS = 1
SAMPLE_WIDTH = 2  # int16

# 40 ms of audio per chunk = 22050 * 0.04 * 2 ≈ 1764 bytes. Small enough
# to start playback fast, large enough to keep Pi syscall overhead low.
_CHUNK_BYTES = 1764

_piper_bin: str | None = None
_voice_path: str | None = None


def init(voice_path: str) -> None:
    """Locate Piper + voice. No-op fail: streaming endpoint will reject."""
    global _piper_bin, _voice_path
    _piper_bin = shutil.which("piper")
    if not _piper_bin:
        log.warning("[stream-tts] piper not on PATH — streaming TTS disabled.")
        return
    from pathlib import Path
    if not Path(voice_path).exists():
        log.warning(f"[stream-tts] voice missing at {voice_path} — disabled.")
        _piper_bin = None
        return
    _voice_path = voice_path
    log.info(f"[stream-tts] ready (voice={voice_path}, rate={SAMPLE_RATE}).")


def is_available() -> bool:
    return _piper_bin is not None and _voice_path is not None


def synthesize_stream(text: str) -> Iterator[bytes]:
    """Yield raw PCM (int16 mono @ SAMPLE_RATE) chunks for `text`.

    Yields nothing if Piper is unavailable or text is blank — caller
    should handle that as 'no audio for this segment'.
    """
    if not is_available() or not text.strip():
        return

    proc = subprocess.Popen(
        [_piper_bin, "--model", _voice_path, "--output-raw"],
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

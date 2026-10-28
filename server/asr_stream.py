"""
Speculative ASR — hides transcription latency inside the VAD tail.

The problem this solves:

The Pi's recorder will not declare end-of-speech until it has heard roughly
0.6-1.0 s of trailing silence. During that entire window the server already
holds every sample of actual speech, but sat idle waiting for the
`end_of_speech` message before starting Whisper. Transcription therefore
began at the worst possible moment — right when the user expects an answer —
and its full cost landed on perceived latency.

The fix is not to decode partial audio (Whisper is poor at that mid-word,
and re-decoding a growing buffer burns the CPU we need for the real run).
Instead we watch the incoming stream ourselves, and once the audio has gone
quiet for a moment we speculatively transcribe the buffer as it stands, in a
worker thread. When `end_of_speech` finally arrives we check whether anything
but silence was appended since that snapshot. Almost always nothing was, so
the already-finished transcript is reused and ASR appears to take ~0 ms.

If the user was merely pausing mid-sentence and then kept talking, the
speculation is discarded and we fall back to a normal full decode — the only
cost is some CPU we would otherwise have spent idling.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional, Tuple

import numpy as np

log = logging.getLogger("maya-server")

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2

# Trailing quiet required before we risk a speculative decode. Shorter than
# the Pi's own end-of-speech threshold so the decode starts strictly before
# `end_of_speech` lands.
SPECULATE_AFTER_SILENCE_SECS = 0.25

# Don't speculate on clips shorter than this — too likely to be a false
# trigger, and the decode would be wasted.
MIN_SPECULATE_SECS = 0.6

# Extra audio (beyond the last detected speech) that may be appended after a
# snapshot and still count as "nothing was added". Covers VAD jitter at the
# boundary; pure silence never changes a Whisper transcript.
REUSE_PAD_SECS = 0.20

# RMS below this (int16 scale) counts as silence. The Pi high-pass filters
# and noise-gates before sending, so a fixed floor is adequate here.
SILENCE_RMS = 220.0


def _rms(pcm: bytes) -> float:
    if not pcm:
        return 0.0
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    if a.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(a * a)))


class SpeculativeASR:
    """Tracks one utterance's audio and pre-runs Whisper during the pause."""

    def __init__(self, transcribe_fn, loop_pcm_to_wav):
        """
        Args:
          transcribe_fn: blocking `(wav_bytes) -> (text|None, lang)`.
          loop_pcm_to_wav: `(pcm_bytes, rate) -> wav_bytes`.
        """
        self._transcribe = transcribe_fn
        self._to_wav = loop_pcm_to_wav
        self.reset()

    # ------------------------------------------------------------------ #
    def reset(self) -> None:
        self._buf = bytearray()
        # Byte offset just past the last chunk that contained speech.
        self._last_speech_end = 0
        self._task: Optional[asyncio.Task] = None
        self._task_snapshot_len = 0
        self.hit = False  # set True when a speculation was reused

    # ------------------------------------------------------------------ #
    def feed(self, chunk: bytes) -> None:
        """Append an incoming PCM chunk and update the silence tracker."""
        self._buf.extend(chunk)
        if _rms(chunk) >= SILENCE_RMS:
            self._last_speech_end = len(self._buf)
            # The user resumed speaking, so any in-flight speculation is
            # now decoding a prefix of the utterance. Drop it.
            self._cancel()

    @property
    def pcm(self) -> bytes:
        return bytes(self._buf)

    @property
    def is_empty(self) -> bool:
        return not self._buf

    # ------------------------------------------------------------------ #
    def _cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None
        self._task_snapshot_len = 0

    def _secs(self, n_bytes: int) -> float:
        return n_bytes / (SAMPLE_RATE * BYTES_PER_SAMPLE)

    # ------------------------------------------------------------------ #
    def maybe_speculate(self) -> None:
        """Start a background decode if the stream has gone quiet.

        Cheap and idempotent — call it on every received chunk.
        """
        if self._task is not None:
            return  # one in flight already
        total = len(self._buf)
        if self._secs(total) < MIN_SPECULATE_SECS:
            return
        if self._last_speech_end == 0:
            return  # nothing but silence so far
        trailing_silence = self._secs(total - self._last_speech_end)
        if trailing_silence < SPECULATE_AFTER_SILENCE_SECS:
            return

        snapshot = bytes(self._buf)
        self._task_snapshot_len = len(snapshot)
        wav = self._to_wav(snapshot, SAMPLE_RATE)
        self._task = asyncio.create_task(asyncio.to_thread(self._transcribe, wav))
        log.debug(
            f"[asr] speculating on {self._secs(len(snapshot)):.2f}s "
            f"after {trailing_silence:.2f}s quiet"
        )

    # ------------------------------------------------------------------ #
    def _snapshot_is_complete(self) -> bool:
        """True if only silence was appended after the speculative snapshot."""
        if self._task is None or self._task_snapshot_len == 0:
            return False
        pad = int(REUSE_PAD_SECS * SAMPLE_RATE * BYTES_PER_SAMPLE)
        return self._task_snapshot_len + pad >= self._last_speech_end

    async def finalize(self) -> Tuple[Optional[str], str]:
        """Return (text, language) for the full utterance.

        Awaits the speculative decode when it covers all the speech;
        otherwise runs a fresh decode over the complete buffer.
        """
        if self._snapshot_is_complete():
            try:
                result = await self._task
                self.hit = True
                log.info(
                    f"[asr] speculative decode reused "
                    f"({self._secs(self._task_snapshot_len):.2f}s pre-decoded)"
                )
                return result
            except asyncio.CancelledError:
                pass
            except Exception as e:  # noqa: BLE001
                log.warning(f"[asr] speculative decode failed ({e}); redoing.")
            finally:
                self._task = None

        self._cancel()
        wav = self._to_wav(bytes(self._buf), SAMPLE_RATE)
        return await asyncio.to_thread(self._transcribe, wav)

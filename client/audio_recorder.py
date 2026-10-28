"""
Microphone capture with end-of-speech detection.

Two improvements over the original implementation:

1.  Sliding-window silence detection.  The previous code reset the
    `silent_run` counter to 0 on every chunk that VAD voted "speech",
    so a single noise blip (cough, fan tick, mouse click) erased
    multiple seconds of accumulated silence and the recorder would
    happily run all the way to `max_record_seconds`.  We now track
    the last N chunks and end recording when the *fraction* of
    silent chunks in that window crosses a threshold.  One stray
    blip can no longer keep the recording alive.

2.  Trailing-silence trim.  After the loop ends we walk back from the
    last chunk and discard everything past the final speech-vote +
    a small tail.  Whisper then only has to decode the actual speech
    instead of 10+ seconds of silence, which alone slashes STT time
    on a Pi.
"""

from __future__ import annotations

import logging
import wave
from collections import deque
from typing import Deque

import numpy as np
import pyaudio

from noise_suppress import NoiseSuppressor

try:
    import webrtcvad
    _VAD_AVAILABLE = True
except ImportError:
    _VAD_AVAILABLE = False

log = logging.getLogger("maya-client")


class AudioRecorder:
    """Record until the speaker is clearly done, then trim trailing silence."""

    # 20 ms VAD frames at 16 kHz = 320 samples = 640 bytes int16.
    _VAD_FRAME_MS = 20
    # Require at least this much detected speech before silence is allowed
    # to end the recording (stops a cough from looking like a full utterance).
    _MIN_SPEECH_SECONDS = 0.25
    # Window over which we evaluate "is the user done".  Long enough that a
    # natural mid-sentence pause doesn't trigger; short enough that real
    # silence ends the take quickly.
    _SILENCE_WINDOW_SECONDS = 1.0
    # Fraction of the trailing window that must be non-speech to declare done.
    _SILENCE_RATIO = 0.85
    # Buffer kept after the last speech frame when trimming, so we don't
    # cut off the tail of the last word.
    _TAIL_KEEP_SECONDS = 0.25

    def __init__(
        self,
        sample_rate: int,
        channels: int,
        chunk_size: int,
        silence_threshold: float,
        silence_duration: float,
        max_record_seconds: float,
        vad_aggressiveness: int = 3,
        max_silence_after_speech: float = 2.5,
    ):
        self.sample_rate = sample_rate
        self.channels = channels
        self.chunk_size = chunk_size
        self.silence_threshold = silence_threshold
        self.silence_duration = silence_duration
        self.max_record_seconds = max_record_seconds
        # Hard upper bound on continuous silence after the user has been
        # heard once. Stops the recorder from running to `max_record_seconds`
        # in noisy rooms where VAD's sliding-window check never quite
        # crosses the silence ratio.
        self.max_silence_after_speech = max_silence_after_speech

        # Per-chunk high-pass filter + (optional) full-clip spectral
        # noise gate. Applied to both the batch and streaming paths so
        # VAD sees cleaner audio and Whisper transcribes more reliably.
        self._noise = NoiseSuppressor(sample_rate=sample_rate)

        self._vad_frame_samples = int(sample_rate * self._VAD_FRAME_MS / 1000)
        if _VAD_AVAILABLE:
            self._vad = webrtcvad.Vad(max(0, min(3, vad_aggressiveness)))
            log.info(
                f"Speech-end detection: WebRTC VAD "
                f"(aggressiveness={vad_aggressiveness}, "
                f"tail-silence={silence_duration:.1f}s, "
                f"hard-silence-cap={max_silence_after_speech:.1f}s)"
            )
        else:
            self._vad = None
            log.warning(
                "webrtcvad not installed — falling back to RMS-energy detection. "
                "Install with: pip install webrtcvad"
            )

    # ------------------------------------------------------------------ #
    # speech / silence classification
    # ------------------------------------------------------------------ #
    def _is_speech(self, data: bytes) -> bool:
        if self._vad is not None:
            return self._is_speech_vad(data)
        return self._is_speech_rms(data)

    def _is_speech_vad(self, data: bytes) -> bool:
        """Vote across the 20 ms VAD frames packed into this chunk."""
        frame_bytes = self._vad_frame_samples * 2  # int16 = 2 bytes
        n_frames = len(data) // frame_bytes
        if n_frames == 0:
            return False
        votes = 0
        for i in range(n_frames):
            f = data[i * frame_bytes : (i + 1) * frame_bytes]
            if self._vad.is_speech(f, self.sample_rate):
                votes += 1
        # Stricter "is speech" — majority of frames AND > 1 frame.
        return votes >= max(2, (n_frames * 2) // 3)

    def _is_speech_rms(self, data: bytes) -> bool:
        a = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        return float(np.sqrt(np.mean(a ** 2))) >= self.silence_threshold

    # ------------------------------------------------------------------ #
    # main capture loop
    # ------------------------------------------------------------------ #
    def record_until_silence(
        self, stream: pyaudio.Stream, preroll: list[bytes] | None = None
    ) -> bytes:
        chunks_per_sec = self.sample_rate / self.chunk_size

        # window-based silence detection — robust to single-chunk noise blips
        window_chunks = max(2, int(self._SILENCE_WINDOW_SECONDS * chunks_per_sec))
        # The user-tunable silence_duration scales the window minimum length.
        # Effective tail-silence length = silence_duration capped at window.
        min_silent_in_window = max(
            1, int(min(self.silence_duration, self._SILENCE_WINDOW_SECONDS) * chunks_per_sec)
        )

        max_chunks = int(self.max_record_seconds * chunks_per_sec)
        min_speech_chunks = max(1, int(self._MIN_SPEECH_SECONDS * chunks_per_sec))
        # Hard upper bound on consecutive silent chunks after speech.
        max_post_speech_silent_chunks = max(
            1, int(self.max_silence_after_speech * chunks_per_sec)
        )

        frames: list[bytes] = []
        speech_flags: list[bool] = []
        recent: Deque[bool] = deque(maxlen=window_chunks)
        speech_chunks = 0
        consecutive_silent = 0  # since last speech chunk

        # New recording → fresh streaming HPF state.
        self._noise.reset_stream()

        # Replay the wake-word pre-roll first so the start of the user's
        # query (spoken right after the wake word) isn't lost. These are
        # raw chunks captured during wake listening; run them through the
        # same per-chunk cleaner so VAD sees consistent audio.
        if preroll:
            for raw in preroll:
                data = self._noise.reduce_chunk(raw)
                is_sp = self._is_speech(data)
                frames.append(data)
                speech_flags.append(is_sp)
                recent.append(is_sp)
                if is_sp:
                    speech_chunks += 1
                    consecutive_silent = 0
                else:
                    consecutive_silent += 1
            log.info(f"Recording (pre-roll: {len(preroll)} chunk(s) prepended)...")

        log.info(
            f"Recording... (stops after ~{self.silence_duration:.1f}s of silence "
            f"in a {self._SILENCE_WINDOW_SECONDS:.1f}s window, hard cap "
            f"{self.max_silence_after_speech:.1f}s of silence after speech)"
        )

        while len(frames) < max_chunks:
            raw = stream.read(self.chunk_size, exception_on_overflow=False)
            data = self._noise.reduce_chunk(raw)  # high-pass before VAD
            is_sp = self._is_speech(data)
            frames.append(data)
            speech_flags.append(is_sp)
            recent.append(is_sp)

            if is_sp:
                speech_chunks += 1
                consecutive_silent = 0
            else:
                consecutive_silent += 1

            # Need at least some speech, a full window, and enough silence in it.
            if (
                speech_chunks >= min_speech_chunks
                and len(recent) == recent.maxlen
            ):
                silent_in_window = sum(1 for v in recent if not v)
                if (
                    silent_in_window >= min_silent_in_window
                    and silent_in_window >= int(self._SILENCE_RATIO * window_chunks)
                ):
                    break

            # Hard cap: even if VAD's window check never fires (noisy
            # room), force-end after this much continuous silence.
            if (
                speech_chunks >= min_speech_chunks
                and consecutive_silent >= max_post_speech_silent_chunks
            ):
                log.info(
                    f"Hard silence cap hit "
                    f"({self.max_silence_after_speech:.1f}s after last speech) "
                    "— ending recording."
                )
                break

        duration = len(frames) / chunks_per_sec
        log.info(f"Recorded {duration:.1f}s ({len(frames)} chunks)")

        # Trim trailing silence so Whisper isn't fed dead air.
        trimmed = self._trim_trailing_silence(frames, speech_flags, chunks_per_sec)
        if len(trimmed) < len(frames):
            saved = (len(frames) - len(trimmed)) / chunks_per_sec
            log.info(f"Trimmed {saved:.1f}s of trailing silence before STT")

        return b"".join(trimmed)

    # ------------------------------------------------------------------ #
    # streaming capture — yields chunks live while detecting end-of-speech
    # ------------------------------------------------------------------ #
    def stream_until_silence(
        self, stream: pyaudio.Stream, preroll: list[bytes] | None = None
    ):
        """Generator: yield int16 PCM chunks (HPF-cleaned) as captured.

        Stops when end-of-speech is detected (same VAD heuristic as
        `record_until_silence`) so the WebSocket layer can mirror this
        directly into the network without buffering the full clip.

        `preroll` is an optional list of raw chunks captured just before
        the wake word fired; they are cleaned and yielded first so the
        start of the user's query isn't dropped in the wake→record gap.
        """
        chunks_per_sec = self.sample_rate / self.chunk_size
        window_chunks = max(2, int(self._SILENCE_WINDOW_SECONDS * chunks_per_sec))
        min_silent_in_window = max(
            1,
            int(min(self.silence_duration, self._SILENCE_WINDOW_SECONDS) * chunks_per_sec),
        )
        max_chunks = int(self.max_record_seconds * chunks_per_sec)
        min_speech_chunks = max(1, int(self._MIN_SPEECH_SECONDS * chunks_per_sec))
        max_post_speech_silent_chunks = max(
            1, int(self.max_silence_after_speech * chunks_per_sec)
        )

        recent: Deque[bool] = deque(maxlen=window_chunks)
        speech_chunks = 0
        consecutive_silent = 0
        n = 0

        # Reset HPF state at the start of each utterance.
        self._noise.reset_stream()

        # Replay the wake-word pre-roll first (see record_until_silence).
        if preroll:
            for raw in preroll:
                data = self._noise.reduce_chunk(raw)
                is_sp = self._is_speech(data)
                recent.append(is_sp)
                if is_sp:
                    speech_chunks += 1
                    consecutive_silent = 0
                else:
                    consecutive_silent += 1
                yield data
                n += 1
            log.info(f"[stream] pre-roll: {len(preroll)} chunk(s) prepended")

        log.info(
            f"Streaming mic... (stops after ~{self.silence_duration:.1f}s of "
            f"silence in a {self._SILENCE_WINDOW_SECONDS:.1f}s window, hard cap "
            f"{self.max_silence_after_speech:.1f}s post-speech silence)"
        )

        while n < max_chunks:
            raw = stream.read(self.chunk_size, exception_on_overflow=False)
            data = self._noise.reduce_chunk(raw)  # clean before VAD/upload
            is_sp = self._is_speech(data)
            recent.append(is_sp)
            if is_sp:
                speech_chunks += 1
                consecutive_silent = 0
            else:
                consecutive_silent += 1
            yield data
            n += 1

            if speech_chunks >= min_speech_chunks and len(recent) == recent.maxlen:
                silent = sum(1 for v in recent if not v)
                if silent >= min_silent_in_window and silent >= int(
                    self._SILENCE_RATIO * window_chunks
                ):
                    break

            # Hard post-speech silence cap.
            if (
                speech_chunks >= min_speech_chunks
                and consecutive_silent >= max_post_speech_silent_chunks
            ):
                log.info(
                    f"[stream] Hard silence cap hit "
                    f"({self.max_silence_after_speech:.1f}s) — ending stream."
                )
                break

        log.info(f"Streamed {n / chunks_per_sec:.1f}s ({n} chunks)")

    def _trim_trailing_silence(
        self,
        frames: list[bytes],
        speech_flags: list[bool],
        chunks_per_sec: float,
    ) -> list[bytes]:
        """Cut everything after (last_speech_chunk + tail buffer)."""
        last_speech = -1
        for i in range(len(speech_flags) - 1, -1, -1):
            if speech_flags[i]:
                last_speech = i
                break
        if last_speech < 0:
            return frames  # nothing detected — leave alone
        tail = max(1, int(self._TAIL_KEEP_SECONDS * chunks_per_sec))
        end = min(len(frames), last_speech + 1 + tail)
        return frames[:end]

    # ------------------------------------------------------------------ #
    # save
    # ------------------------------------------------------------------ #
    @staticmethod
    def _normalize(audio_data: bytes) -> bytes:
        """Peak-normalise to ~-3.5 dBFS before saving (boosts quiet Pi mics)."""
        samples = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32)
        if samples.size == 0:
            return audio_data
        peak = float(np.max(np.abs(samples)))
        if peak < 100:
            return audio_data
        target = 22000
        gain = min(target / peak, 6.0)
        if gain <= 1.05:
            return audio_data
        boosted = np.clip(samples * gain, -32768, 32767).astype(np.int16)
        return boosted.tobytes()

    def save_wav(self, audio_data: bytes, path: str):
        # Full-clip spectral noise gate (uses the leading silence as
        # the noise profile) — gives Whisper much cleaner input than
        # the per-chunk HPF alone. No-op if `noisereduce` is missing.
        audio_data = self._noise.reduce_full(audio_data)
        audio_data = self._normalize(audio_data)
        with wave.open(path, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio_data)

"""
Server-side speech-to-text using faster-whisper.

The Pi uploads short trimmed WAVs (~2-3 s, ~30 KB) to /ask_audio.
This module decodes them in 1-2 s on x86, replacing 15-30 s of
on-Pi Whisper time. Loaded once at startup, reused per request.
"""
from __future__ import annotations

import io
import logging
from typing import Optional, Tuple

log = logging.getLogger("maya-server")

_model = None
_pinned_language: Optional[str] = None

# Short "context priming" string passed to Whisper as `initial_prompt`.
# Steers the decoder toward expected vocabulary so domain terms
# ("sports facilities", "admissions", "Maya Devi University") win over
# acoustically similar but wrong words ("Help me out the sports..."
# instead of "Tell me about the sports..."). Set via `init(...)`.
_initial_prompt: Optional[str] = None

# Default prompt — covers the common ways visitors phrase questions
# plus the college-specific proper nouns. Whisper biases toward this
# vocabulary but is NOT forced to use it, so other phrasings still work.
_DEFAULT_INITIAL_PROMPT = (
    "Maya Devi University. Tell me about the admissions. "
    "Tell me about the sports facilities, the library, the canteen, "
    "the hostel, the fees, the campus, the courses, the departments, "
    "the principal, the timetable. Where is the office? "
    "What are the timings? B Tech, M Tech, BCA, MBA."
)


def init(
    model_size: str = "base.en",
    language: str = "en",
    initial_prompt: Optional[str] = None,
) -> None:
    """Load the Whisper model. Call once at server startup.

    Pin a language whenever possible — auto-detect adds 5-15 s and
    measurably hurts accuracy on short clips. `initial_prompt` biases
    decoding toward college-domain vocabulary; pass an empty string to
    disable, omit to use the built-in default.
    """
    global _model, _pinned_language, _initial_prompt
    from faster_whisper import WhisperModel

    log.info(f"Loading Whisper model '{model_size}' on server...")
    _model = WhisperModel(model_size, device="cpu", compute_type="int8")
    _pinned_language = (language or "").strip().lower() or None
    if _pinned_language:
        log.info(f"Whisper language pinned to '{_pinned_language}'")
    if initial_prompt is None:
        _initial_prompt = _DEFAULT_INITIAL_PROMPT
    else:
        _initial_prompt = initial_prompt.strip() or None
    if _initial_prompt:
        log.info(f"Whisper initial_prompt set ({len(_initial_prompt)} chars).")
    log.info("Whisper model ready.")


def is_ready() -> bool:
    return _model is not None


def transcribe_bytes(wav_bytes: bytes) -> Tuple[Optional[str], str]:
    """
    Transcribe a WAV blob.

    Returns (text, detected_language).
    `text` is None when the language is unsupported (we accept en/hi only
    when not pinned). Empty `text` is a valid result for silent audio.

    faster-whisper accepts a file-like object directly, so we pass a
    BytesIO wrapper instead of round-tripping through a temp file —
    one fewer disk write + read on every audio request.
    """
    if _model is None:
        raise RuntimeError("ASR not initialised — call asr.init() first.")

    kwargs = dict(
        beam_size=1,            # greedy — fast, fine for short queries
        vad_filter=False,       # client trims trailing silence already
        condition_on_previous_text=False,
    )
    if _pinned_language:
        kwargs["language"] = _pinned_language
    if _initial_prompt:
        kwargs["initial_prompt"] = _initial_prompt

    segments, info = _model.transcribe(io.BytesIO(wav_bytes), **kwargs)
    text = " ".join(seg.text.strip() for seg in segments).strip()
    lang = info.language

    if not _pinned_language and lang not in ("hi", "en"):
        return None, lang
    return text, lang

"""
Server-side speech-to-text using faster-whisper.

The Pi uploads short trimmed WAVs (~2-3 s, ~30 KB) to /ask_audio.
This module decodes them in 1-2 s on x86, replacing 15-30 s of
on-Pi Whisper time. Loaded once at startup, reused per request.
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Optional, Tuple

log = logging.getLogger("maya-server")

_model = None
_pinned_language: Optional[str] = None


def init(model_size: str = "base.en", language: str = "en") -> None:
    """Load the Whisper model. Call once at server startup.

    Pin a language whenever possible — auto-detect adds 5-15 s and
    measurably hurts accuracy on short clips.
    """
    global _model, _pinned_language
    from faster_whisper import WhisperModel

    log.info(f"Loading Whisper model '{model_size}' on server...")
    _model = WhisperModel(model_size, device="cpu", compute_type="int8")
    _pinned_language = (language or "").strip().lower() or None
    if _pinned_language:
        log.info(f"Whisper language pinned to '{_pinned_language}'")
    log.info("Whisper model ready.")


def is_ready() -> bool:
    return _model is not None


def transcribe_bytes(wav_bytes: bytes) -> Tuple[Optional[str], str]:
    """
    Transcribe a WAV blob.

    Returns (text, detected_language).
    `text` is None when the language is unsupported (we accept en/hi only
    when not pinned). Empty `text` is a valid result for silent audio.
    """
    if _model is None:
        raise RuntimeError("ASR not initialised — call asr.init() first.")

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(wav_bytes)
        tmp_path = tmp.name

    try:
        kwargs = dict(
            beam_size=1,            # greedy — fast, fine for short queries
            vad_filter=False,       # client trims trailing silence already
            condition_on_previous_text=False,
        )
        if _pinned_language:
            kwargs["language"] = _pinned_language

        segments, info = _model.transcribe(tmp_path, **kwargs)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        lang = info.language

        if not _pinned_language and lang not in ("hi", "en"):
            return None, lang
        return text, lang
    finally:
        try:
            Path(tmp_path).unlink()
        except OSError:
            pass

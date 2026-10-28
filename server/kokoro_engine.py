"""
Shared Kokoro ONNX instance.

`tts.py` (batch) and `streaming_tts.py` (websocket) both want the same
Kokoro model + voices file. Loading it twice would double the resident
memory (~300 MB each) and add ~1-2 s of duplicate startup work.

This module loads the model exactly once on first init() call and
hands the same `Kokoro` object to every consumer. Both TTS modules
import `get_instance()` and share the underlying ONNX runtime.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

log = logging.getLogger("maya-server")

_kokoro = None
_voice_name: str = "af_heart"


def init(model_path: str, voices_path: str, voice_name: str = "af_heart") -> bool:
    """Load Kokoro once. Returns True if ready, False on any failure."""
    global _kokoro, _voice_name
    if _kokoro is not None:
        # Already initialised — just refresh the default voice if it changed.
        _voice_name = voice_name
        return True

    if not (model_path and voices_path):
        return False
    mp, vp = Path(model_path), Path(voices_path)
    if not (mp.exists() and vp.exists()):
        log.warning(
            f"Kokoro files missing — model exists: {mp.exists()}, "
            f"voices exists: {vp.exists()}. English will fall back to Piper."
        )
        return False

    try:
        from kokoro_onnx import Kokoro  # type: ignore
        _kokoro = Kokoro(str(mp), str(vp))
        _voice_name = voice_name
        log.info(f"Kokoro English TTS ready (shared instance, voice={voice_name}).")
        return True
    except Exception as e:
        log.warning(f"Kokoro init failed ({e}) — English will fall back to Piper.")
        return False


def get_instance():
    """Return the shared Kokoro instance, or None if unavailable."""
    return _kokoro


def get_voice_name() -> str:
    return _voice_name


def is_available() -> bool:
    return _kokoro is not None

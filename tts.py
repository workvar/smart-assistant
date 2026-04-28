"""
Text-to-speech for the Maya client.

Tries Piper (neural, natural) first; falls back to pyttsx3 (espeak) if Piper
isn't installed or its voice file is missing. Importing this module never
raises — `speak()` always works, just with degraded quality on fallback.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

# Voice model path — relative to this file.
_VOICE_PATH = Path(__file__).parent / "voices" / "en_US-amy-medium.onnx"
_PIPER_BIN = shutil.which("piper")
_PIPER_AVAILABLE = bool(_PIPER_BIN) and _VOICE_PATH.exists()


def _speak_piper(text: str) -> None:
    """Pipe Piper output directly into aplay (raw 22050 Hz mono S16_LE)."""
    piper = subprocess.Popen(
        [_PIPER_BIN, "--model", str(_VOICE_PATH), "--output-raw"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    aplay = subprocess.Popen(
        ["aplay", "-q", "-r", "22050", "-f", "S16_LE", "-t", "raw", "-"],
        stdin=piper.stdout,
        stderr=subprocess.DEVNULL,
    )
    assert piper.stdin is not None
    piper.stdin.write(text.encode())
    piper.stdin.close()
    aplay.wait()
    piper.wait()


# ---------- pyttsx3 fallback ----------
_pyttsx_engine = None


def _get_pyttsx_engine():
    global _pyttsx_engine
    if _pyttsx_engine is None:
        import pyttsx3
        _pyttsx_engine = pyttsx3.init()
    return _pyttsx_engine


def _speak_pyttsx(text: str) -> None:
    eng = _get_pyttsx_engine()
    eng.say(text)
    eng.runAndWait()


# ---------- public API ----------
def speak(text: str) -> None:
    """Speak `text` aloud. Uses Piper when available, otherwise pyttsx3."""
    if not text.strip():
        return
    try:
        if _PIPER_AVAILABLE:
            _speak_piper(text)
            return
    except Exception as e:
        log.warning("Piper failed (%s); falling back to pyttsx3", e)
    _speak_pyttsx(text)


def engine_name() -> str:
    return "piper" if _PIPER_AVAILABLE else "pyttsx3"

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

# ALSA device used by every aplay call. Empty = system default.
# Set via `set_aplay_device("plughw:1,0")` (find names with: aplay -l).
_aplay_device: str = ""


def set_aplay_device(device: str) -> None:
    """Configure the ALSA device used by every aplay invocation.

    Pass an ALSA device string (e.g. "plughw:1,0", "hw:CARD=Headphones")
    to route TTS to a non-default output. Empty string keeps the system
    default. Find names with `aplay -l`.
    """
    global _aplay_device
    _aplay_device = (device or "").strip()


def _aplay_cmd(extra: list[str]) -> list[str]:
    """Build an aplay command line, injecting -D when a device is configured."""
    cmd = ["aplay", "-q"]
    if _aplay_device:
        cmd += ["-D", _aplay_device]
    return cmd + extra


def _speak_piper(text: str) -> None:
    """Pipe Piper output directly into aplay (raw 22050 Hz mono S16_LE)."""
    piper = subprocess.Popen(
        [_PIPER_BIN, "--model", str(_VOICE_PATH), "--output-raw"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    aplay = subprocess.Popen(
        _aplay_cmd(["-r", "22050", "-f", "S16_LE", "-t", "raw", "-"]),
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


def synthesize_to_wav(text: str, output_path) -> bool:
    """Render `text` to a WAV file using Piper. Returns True on success.

    Used by the phrase cache to pre-render fixed greetings at startup so
    that the hot path can skip Piper's subprocess startup. Returns False
    if Piper isn't available or synthesis failed — callers should then
    fall back to live `speak()`.
    """
    if not _PIPER_AVAILABLE or not text.strip():
        return False
    output_path = Path(output_path)
    try:
        subprocess.run(
            [_PIPER_BIN, "--model", str(_VOICE_PATH),
             "--output_file", str(output_path)],
            input=text.encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=True,
        )
    except Exception as e:
        log.warning("synthesize_to_wav failed for %r: %s", text[:40], e)
        return False
    return output_path.exists() and output_path.stat().st_size > 100


def play_wav_blocking(wav_path) -> None:
    """Play a WAV file via aplay (blocking). No-op if aplay is missing."""
    try:
        subprocess.run(
            _aplay_cmd([str(wav_path)]),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except FileNotFoundError:
        log.warning("aplay not found; cannot play cached WAV %s", wav_path)


def play_wav_bytes(data: bytes) -> bool:
    """Pipe a complete WAV blob into aplay. Used for server-rendered TTS.

    Returns True on success, False if aplay isn't available — callers
    should then fall back to local synthesis (live `speak()`).
    """
    if not data:
        return False
    try:
        proc = subprocess.Popen(
            _aplay_cmd([]),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        log.warning("aplay not found; cannot play server-rendered WAV.")
        return False
    try:
        assert proc.stdin is not None
        proc.stdin.write(data)
        proc.stdin.close()
        proc.wait()
    except Exception as e:
        log.warning(f"play_wav_bytes failed: {e}")
        return False
    return True


def engine_name() -> str:
    return "piper" if _PIPER_AVAILABLE else "pyttsx3"

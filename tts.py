"""
Server-side text-to-speech — dual engine, CPU only.

Routes by language:
  * English (no Devanagari chars) → Kokoro 82M ONNX. Apache 2.0,
    runs faster than realtime on a typical server CPU, and has the
    most natural prosody of any CPU-friendly model.
  * Hindi (any Devanagari char) → Piper hi_IN voice (subprocess).

Falls back gracefully: if Kokoro isn't installed, English routes to
Piper too. If neither is available the server still starts and the
Pi's local Piper takes over for that response.
"""
from __future__ import annotations

import io
import logging
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Optional

import numpy as np

log = logging.getLogger("maya-server")

# Devanagari Unicode range — anything in here flips the route to Hindi.
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")

# Piper (Hindi + English fallback)
_piper_bin: Optional[str] = None
_voice_en: Optional[Path] = None
_voice_hi: Optional[Path] = None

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
    """Discover both back ends. Logs a warning instead of raising so
    the server still starts even if some pieces are missing."""
    global _piper_bin, _voice_en, _voice_hi, _kokoro, _kokoro_voice

    _piper_bin = shutil.which("piper")
    if not _piper_bin:
        log.warning("Piper binary not on PATH — Hindi TTS unavailable.")

    if voice_path_en:
        p = Path(voice_path_en)
        if p.exists():
            _voice_en = p
            log.info(f"Piper English fallback voice: {p.name}")

    if voice_path_hi:
        p = Path(voice_path_hi)
        if p.exists():
            _voice_hi = p
            log.info(f"Piper Hindi voice: {p.name}")
        else:
            log.warning(f"Piper Hindi voice missing at {p} — Hindi TTS disabled.")

    if kokoro_model and kokoro_voices:
        try:
            from kokoro_onnx import Kokoro  # type: ignore
            mp, vp = Path(kokoro_model), Path(kokoro_voices)
            if mp.exists() and vp.exists():
                _kokoro = Kokoro(str(mp), str(vp))
                _kokoro_voice = kokoro_voice_name
                log.info(f"Kokoro English TTS ready (voice={kokoro_voice_name}).")
            else:
                log.warning(
                    f"Kokoro files missing — model exists: {mp.exists()}, "
                    f"voices exists: {vp.exists()}. English will use Piper."
                )
        except Exception as e:
            log.warning(f"Kokoro init failed ({e}) — English will use Piper.")


def is_available() -> bool:
    return _kokoro is not None or _voice_en is not None or _voice_hi is not None


def detect_lang(text: str) -> str:
    """'hi' if any Devanagari character is present, else 'en'."""
    return "hi" if _DEVANAGARI.search(text) else "en"


def synthesize(text: str) -> bytes:
    """Render `text` to a WAV blob. Returns empty bytes when unavailable
    or on failure — callers should fall back to client-side TTS in that
    case rather than treat it as an error.
    """
    if not text.strip() or not is_available():
        return b""

    if detect_lang(text) == "hi":
        return _synth_piper(text, _voice_hi or _voice_en)

    # English: prefer Kokoro for naturalness; fall back to Piper if needed.
    if _kokoro is not None:
        wav = _synth_kokoro(text)
        if wav:
            return wav
    return _synth_piper(text, _voice_en)


# --------------------------------------------------------------------------
# back-end helpers
# --------------------------------------------------------------------------
def _synth_kokoro(text: str) -> bytes:
    try:
        samples, rate = _kokoro.create(
            text, voice=_kokoro_voice, speed=1.0, lang="en-us"
        )
    except Exception as e:
        log.warning(f"Kokoro synth failed: {e}")
        return b""

    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(rate))
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _synth_piper(text: str, voice_path: Optional[Path]) -> bytes:
    if voice_path is None or _piper_bin is None:
        return b""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        out_path = tmp.name
    try:
        subprocess.run(
            [_piper_bin, "--model", str(voice_path), "--output_file", out_path],
            input=text.encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
        return Path(out_path).read_bytes()
    except Exception as e:
        log.warning(f"Piper synth failed: {e}")
        return b""
    finally:
        try:
            Path(out_path).unlink()
        except OSError:
            pass

"""
Server-side text-to-speech using Piper.

Renders LLM replies into a WAV blob in memory and ships the bytes
back to the Pi inside /ask_audio. Cached/fixed phrases stay on the
Pi (already instant); only dynamic responses are TTS'd here.

Gracefully degrades: if Piper isn't installed on the server,
`synthesize()` returns empty bytes and the client falls back to
local TTS for that one response.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("maya-server")

_piper_bin: str | None = None
_voice_path: Path | None = None


def init(voice_path: str) -> None:
    """Locate the Piper binary and voice model.

    Logs a warning instead of raising — server starts fine without TTS,
    just falls back to client-side speech for dynamic replies.
    """
    global _piper_bin, _voice_path
    _piper_bin = shutil.which("piper")
    if not _piper_bin:
        log.warning("Piper binary not on PATH — server-side TTS disabled.")
        return

    vp = Path(voice_path)
    if not vp.exists():
        log.warning(f"Piper voice model missing at {vp} — server-side TTS disabled.")
        return

    _voice_path = vp
    log.info(f"Piper TTS ready (voice={vp.name}).")


def is_available() -> bool:
    return _piper_bin is not None and _voice_path is not None


def synthesize(text: str) -> bytes:
    """Render `text` to a WAV blob. Returns empty bytes when unavailable
    or on failure — callers should fall back to client-side TTS in that
    case rather than treat it as an error.
    """
    if not is_available() or not text.strip():
        return b""

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        out_path = tmp.name
    try:
        subprocess.run(
            [_piper_bin, "--model", str(_voice_path), "--output_file", out_path],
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

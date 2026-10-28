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
import threading
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

# Voice model path — relative to this file.
_VOICE_PATH = Path(__file__).parent / "voices" / "en_US-amy-medium.onnx"

# Optional URL of the Maya server — when set, `synthesize_to_wav` prefers
# the server's Kokoro voice (natural English) over Piper/espeak locally.
# Set at client startup via `set_server_url(...)`. Empty = disabled.
_server_url: str = ""


def set_server_url(base_url: str) -> None:
    """Tell this module which Maya server to use for cache pre-rendering."""
    global _server_url
    _server_url = (base_url or "").rstrip("/")

# `shutil.which` was previously called at import time, which forked /
# stat'd PATH on every import of this module (phrase_cache, interrupt,
# media_player, client). Defer it to first use and cache the result so
# subsequent calls are free. Saves Pi cold-start time on every consumer
# of this module.
_PIPER_BIN: Optional[str] = None
_PIPER_LOOKED_UP = False


def _resolve_piper() -> Optional[str]:
    global _PIPER_BIN, _PIPER_LOOKED_UP
    if not _PIPER_LOOKED_UP:
        _PIPER_BIN = shutil.which("piper")
        _PIPER_LOOKED_UP = True
    return _PIPER_BIN


def _piper_available() -> bool:
    return bool(_resolve_piper()) and _VOICE_PATH.exists()

# ALSA device used by every aplay call. Empty = system default.
# Set via `set_aplay_device("plughw:1,0")` (find names with: aplay -l).
_aplay_device: str = ""

# ---------------------------------------------------------------------------
# Active-playback registry — used by `stop_playback()` to interrupt mid-utter
# when the wake word fires during TTS.
# ---------------------------------------------------------------------------
_active_lock = threading.Lock()
_active_procs: list[subprocess.Popen] = []


def _register(proc: subprocess.Popen) -> None:
    with _active_lock:
        _active_procs.append(proc)


def _unregister(proc: subprocess.Popen) -> None:
    with _active_lock:
        try:
            _active_procs.remove(proc)
        except ValueError:
            pass


def stop_playback() -> None:
    """Terminate any in-flight TTS playback subprocesses immediately.

    Called by the wake-word interrupt path so Maya can be cut off
    mid-sentence the moment the user calls her again.
    """
    with _active_lock:
        procs = list(_active_procs)
        _active_procs.clear()
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass
    for p in procs:
        try:
            p.wait(timeout=0.5)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    # Best-effort stop for the pyttsx3 fallback path.
    global _pyttsx_engine
    if _pyttsx_engine is not None:
        try:
            _pyttsx_engine.stop()
        except Exception:
            pass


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
    """Pipe Piper output directly into aplay (raw 22050 Hz mono S16_LE).

    Captures aplay stderr (instead of /dev/null) so ALSA open failures
    on the configured `plughw:` device surface as a real log line, and
    so we can transparently retry on the `default` device if needed.
    """
    aplay_args = ["-r", "22050", "-f", "S16_LE", "-t", "raw", "-"]

    def _try(cmd: list[str]) -> tuple[int, str]:
        piper = subprocess.Popen(
            [_resolve_piper(), "--model", str(_VOICE_PATH), "--output-raw"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        aplay = subprocess.Popen(
            cmd,
            stdin=piper.stdout,
            stderr=subprocess.PIPE,
        )
        # piper.stdout is now owned by aplay; close our handle so the
        # broken-pipe propagates correctly when aplay exits early.
        if piper.stdout is not None:
            piper.stdout.close()
        _register(piper)
        _register(aplay)
        err = b""
        try:
            assert piper.stdin is not None
            try:
                piper.stdin.write(text.encode())
                piper.stdin.close()
            except (BrokenPipeError, OSError):
                # Playback was interrupted (stop_playback killed the chain).
                pass
            _, err = aplay.communicate()
            piper.wait()
        finally:
            _unregister(piper)
            _unregister(aplay)
        return aplay.returncode, err.decode("utf-8", "replace") if err else ""

    rc, err = _try(_aplay_cmd(aplay_args))
    if rc == 0 or not _aplay_device:
        if rc != 0:
            log.warning(
                "live TTS aplay failed (rc=%d) on '<default>': %s",
                rc, err.strip() or "<no stderr>",
            )
        return

    log.warning(
        "live TTS aplay failed (rc=%d) on device %r: %s — retrying on default.",
        rc, _aplay_device, err.strip() or "<no stderr>",
    )
    rc2, err2 = _try(["aplay", "-q"] + aplay_args)
    if rc2 == 0:
        log.info("live TTS fell back to system default device successfully.")
    else:
        log.warning("live TTS aplay fallback also failed: %s", err2.strip())


# ---------- espeak fallback (used when Piper isn't installed) ----------
# pyttsx3 → espeak on Linux invokes its own internal aplay against the
# system default ALSA device — which on this Pi is misconfigured (the
# journal is full of "Unknown PCM" config errors) so it dies with
# `aplay: audio open error: Unknown error 524`. Bypass pyttsx3 entirely:
# call espeak ourselves to produce WAV bytes and play them through our
# own aplay path, which already targets the auto-detected `plughw:` jack
# and has stderr capture + default-device fallback.

def _resolve_espeak() -> Optional[str]:
    """Locate the espeak binary, preferring espeak-ng. Cached after first hit."""
    return shutil.which("espeak-ng") or shutil.which("espeak")


def _espeak_to_wav_bytes(text: str) -> bytes:
    """Run `espeak --stdout` and return the WAV blob it produces."""
    bin_path = _resolve_espeak()
    if not bin_path:
        return b""
    try:
        proc = subprocess.run(
            [bin_path, "--stdout", text],
            capture_output=True,
            timeout=30,
            check=False,
        )
    except Exception as e:
        log.warning("espeak invocation failed: %s", e)
        return b""
    if proc.returncode != 0:
        log.warning(
            "espeak exited rc=%d: %s",
            proc.returncode,
            (proc.stderr or b"").decode("utf-8", "replace").strip(),
        )
    return proc.stdout or b""


def _speak_espeak(text: str) -> bool:
    """Synthesize with espeak and play through our aplay path. True on success."""
    wav = _espeak_to_wav_bytes(text)
    if not wav:
        return False
    try:
        return _aplay_with_fallback([], stdin_data=wav)
    except FileNotFoundError:
        return False


# ---------- pyttsx3 fallback (last resort) ----------
_pyttsx_engine = None


def _get_pyttsx_engine():
    global _pyttsx_engine
    if _pyttsx_engine is None:
        import pyttsx3
        _pyttsx_engine = pyttsx3.init()
    return _pyttsx_engine


def _speak_pyttsx(text: str) -> None:
    # Prefer our explicit espeak → aplay chain (uses the auto-detected
    # `plughw:` jack instead of espeak's own broken-default open).
    if _resolve_espeak() and _speak_espeak(text):
        return
    eng = _get_pyttsx_engine()
    eng.say(text)
    eng.runAndWait()


# ---------- public API ----------
def speak(text: str) -> None:
    """Speak `text` aloud. Uses Piper when available, otherwise pyttsx3."""
    if not text.strip():
        return
    try:
        if _piper_available():
            _speak_piper(text)
            return
    except Exception as e:
        log.warning("Piper failed (%s); falling back to pyttsx3", e)
    _speak_pyttsx(text)


def _synthesize_via_server(text: str, output_path: Path) -> bool:
    """Ask the Maya server to render `text` with its Kokoro voice."""
    if not _server_url:
        return False
    try:
        import requests  # local import to keep cold-start fast
        r = requests.post(
            f"{_server_url}/tts",
            json={"text": text},
            timeout=30,
        )
        if r.status_code != 200 or not r.content:
            log.debug(
                "server /tts returned %d for %r", r.status_code, text[:40]
            )
            return False
        output_path.write_bytes(r.content)
        return output_path.stat().st_size > 100
    except Exception as e:
        log.debug("server /tts failed for %r: %s", text[:40], e)
        return False


def synthesize_to_wav(text: str, output_path) -> bool:
    """Render `text` to a WAV file. Returns True on success.

    Priority order (best voice first):
      1. Maya server `/tts` (Kokoro — natural English)
      2. Local Piper (neural, natural)
      3. espeak-ng / espeak (robotic but always works)

    Cached WAVs are played through our `aplay` path with proper device
    targeting, so once a phrase is rendered once we never fall back to
    live TTS for it.
    """
    if not text.strip():
        return False
    output_path = Path(output_path)

    # 1. Try the server (natural Kokoro voice).
    if _synthesize_via_server(text, output_path):
        return True

    if _piper_available():
        try:
            subprocess.run(
                [_resolve_piper(), "--model", str(_VOICE_PATH),
                 "--output_file", str(output_path)],
                input=text.encode(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
                check=True,
            )
        except Exception as e:
            log.warning("Piper synthesize_to_wav failed for %r: %s", text[:40], e)
        else:
            if output_path.exists() and output_path.stat().st_size > 100:
                return True

    # Espeak fallback — robotic but functional, and produces a real WAV
    # we can play deterministically through our aplay path.
    bin_path = _resolve_espeak()
    if not bin_path:
        return False
    try:
        subprocess.run(
            [bin_path, "-w", str(output_path), text],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=True,
        )
    except Exception as e:
        log.warning("espeak synthesize_to_wav failed for %r: %s", text[:40], e)
        return False
    return output_path.exists() and output_path.stat().st_size > 100


def _run_aplay(cmd: list[str], stdin_data: bytes | None = None) -> tuple[int, str]:
    """Run an aplay command, return (returncode, stderr_text).

    Captures stderr so the caller can detect ALSA open failures
    ("Unknown error 524", "Device or resource busy", etc.) instead of
    silently dropping the playback.
    """
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    _register(proc)
    try:
        _, stderr = proc.communicate(stdin_data)
    except Exception:
        proc.kill()
        proc.wait()
        raise
    finally:
        _unregister(proc)
    return proc.returncode, (stderr.decode("utf-8", "replace") if stderr else "")


def _aplay_with_fallback(extra: list[str], stdin_data: bytes | None = None) -> bool:
    """Try the configured aplay device; on ALSA open failure, retry on `default`.

    Error 524 (ENOTSUPP) and similar open errors usually mean the
    `plughw:` device the auto-detector picked is being held by
    PyAudio (the wake-cue / thinking-sound / streaming-player streams).
    The system `default` device routes through ALSA's `dmix` plugin,
    which mixes multiple openers — so the retry almost always succeeds.
    """
    rc, err = _run_aplay(_aplay_cmd(extra), stdin_data)
    if rc == 0:
        return True

    # Anything non-zero is a failed play — log it and try `default`.
    log.warning(
        "aplay failed (rc=%d) on device %r: %s",
        rc, _aplay_device or "<default>", err.strip() or "<no stderr>",
    )
    if not _aplay_device:
        return False  # already on default; nothing more to try

    fallback_cmd = ["aplay", "-q"] + extra
    rc2, err2 = _run_aplay(fallback_cmd, stdin_data)
    if rc2 == 0:
        log.info("aplay fell back to system default device successfully.")
        return True
    log.warning("aplay fallback to default also failed: %s", err2.strip())
    return False


def play_wav_blocking(wav_path) -> None:
    """Play a WAV file via aplay (blocking). No-op if aplay is missing.

    On ALSA failure (device busy, format unsupported), falls back to
    the system `default` device so the user still hears the phrase.
    """
    try:
        _aplay_with_fallback([str(wav_path)])
    except FileNotFoundError:
        log.warning("aplay not found; cannot play cached WAV %s", wav_path)


def play_wav_bytes(data: bytes) -> bool:
    """Pipe a complete WAV blob into aplay. Used for server-rendered TTS.

    Returns True on success, False if aplay isn't available or the
    playback failed even after the `default`-device fallback. Callers
    should then fall back to local synthesis (live `speak()`).
    """
    if not data:
        return False
    try:
        return _aplay_with_fallback([], stdin_data=data)
    except FileNotFoundError:
        log.warning("aplay not found; cannot play server-rendered WAV.")
        return False
    except Exception as e:
        log.warning(f"play_wav_bytes failed: {e}")
        return False


def engine_name() -> str:
    return "piper" if _piper_available() else "pyttsx3"

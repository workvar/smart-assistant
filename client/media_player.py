"""
Bundled-audio playback for the easter-egg songs.

Files live in `media/` next to the client and are played from disk
(no runtime fetching). Supports .mp3 (via mpg123) and .wav (via aplay).
Honours the same ALSA device that TTS is using, so easter-egg audio
goes out the 3.5mm jack along with everything else.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import tts as tts_engine

log = logging.getLogger("maya-client")
MEDIA_DIR = Path(__file__).parent / "media"


class MediaPlayer:
    """Single-track player. Starting a new track stops the previous one."""

    def __init__(self):
        self._proc: Optional[subprocess.Popen] = None

    # ------------------------------------------------------------------ #
    # lookup
    # ------------------------------------------------------------------ #
    @staticmethod
    def _resolve(stem: str) -> Optional[Path]:
        """Find `media/<stem>.mp3` or `.wav`, whichever exists."""
        for ext in (".mp3", ".wav", ".ogg"):
            p = MEDIA_DIR / f"{stem}{ext}"
            if p.exists():
                return p
        return None

    # ------------------------------------------------------------------ #
    # playback
    # ------------------------------------------------------------------ #
    def play(self, stem: str) -> bool:
        """Start playback non-blocking. Returns True iff playback started."""
        path = self._resolve(stem)
        if path is None:
            log.warning(f"Media missing: {MEDIA_DIR}/{stem}.[mp3|wav|ogg]")
            return False

        self.stop()

        cmd = self._build_command(path)
        if cmd is None:
            return False

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            log.info(f"Playing media: {path.name}")
            return True
        except FileNotFoundError as e:
            log.error(f"Media playback failed (missing binary): {e}")
            return False

    def _build_command(self, path: Path) -> Optional[list]:
        ext = path.suffix.lower()
        device = tts_engine._aplay_device  # honour the same routing

        if ext == ".mp3":
            if not shutil.which("mpg123"):
                log.error("mpg123 not installed — cannot play .mp3 files. "
                          "Install with: sudo apt install mpg123")
                return None
            cmd = ["mpg123", "-q"]
            if device:
                cmd += ["-a", device]
            cmd.append(str(path))
            return cmd

        # .wav / .ogg → aplay (handles both via libsndfile)
        cmd = ["aplay", "-q"]
        if device:
            cmd += ["-D", device]
        cmd.append(str(path))
        return cmd

    # ------------------------------------------------------------------ #
    # control
    # ------------------------------------------------------------------ #
    def wait(self) -> None:
        """Block until playback ends naturally."""
        if self._proc is None:
            return
        try:
            self._proc.wait()
        except KeyboardInterrupt:
            self.stop()
            raise
        finally:
            self._proc = None

    def stop(self) -> None:
        if self._proc is None:
            return
        try:
            self._proc.terminate()
            self._proc.wait(timeout=2)
        except Exception:
            try:
                self._proc.kill()
            except Exception:
                pass
        self._proc = None

    def is_playing(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

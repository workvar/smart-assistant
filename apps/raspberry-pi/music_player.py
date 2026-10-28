"""
YouTube-Music playback for the "Hufflepuff <song>" command.

Two-step pipeline:

  1. `yt-dlp` resolves the YouTube Music search query to the top hit's
     direct audio stream URL.
  2. `mpv` plays the URL with no video, routed to the same ALSA device
     TTS uses so playback comes out of the configured speaker.

Subprocess-based so playback can be killed mid-track when the wake
word fires (same pattern as the TTS interrupt). Both binaries are
optional — if either is missing, `play()` returns False and the
caller can fall back to a polite "music isn't available" reply.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
from typing import Optional

log = logging.getLogger("maya-client")


class MusicPlayer:
    """Searches YouTube Music for a query and plays the top result."""

    # Tools required on PATH:
    #   yt-dlp  → search + URL extraction (pip install yt-dlp)
    #   mpv     → audio playback         (sudo apt install mpv)

    def __init__(self, alsa_device: str = ""):
        self._proc: Optional[subprocess.Popen] = None
        self._alsa_device = (alsa_device or "").strip()
        self._mpv = shutil.which("mpv")
        self._yt_dlp = shutil.which("yt-dlp")
        if not self._mpv:
            log.warning(
                "[music] mpv not on PATH — install with: sudo apt install mpv"
            )
        if not self._yt_dlp:
            log.warning(
                "[music] yt-dlp not on PATH — install with: pip install yt-dlp"
            )

    def is_available(self) -> bool:
        return self._mpv is not None and self._yt_dlp is not None

    # ------------------------------------------------------------------ #
    # search + play
    # ------------------------------------------------------------------ #
    def play(self, query: str) -> bool:
        """Search YouTube Music for `query` and start playback async.

        Returns True if a track was found and playback launched, False
        on any failure (no tools, no result, mpv refused to start).
        """
        if not self.is_available() or not query.strip():
            return False
        self.stop()

        url = self._resolve(query.strip())
        if not url:
            return False

        cmd = [self._mpv, "--no-video", "--really-quiet", "--no-input-terminal"]
        if self._alsa_device:
            # mpv ALSA device syntax: "alsa/<device>" — accepts the
            # same plughw/CARD strings as aplay.
            cmd += [f"--audio-device=alsa/{self._alsa_device}"]
        cmd.append(url)

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            log.info(f"[music] playing: {query}")
            return True
        except Exception as e:
            log.error(f"[music] mpv failed to start: {e}")
            self._proc = None
            return False

    def _resolve(self, query: str) -> Optional[str]:
        """Run yt-dlp to get the top YouTube Music hit's audio URL."""
        try:
            result = subprocess.run(
                [
                    self._yt_dlp,
                    f"ytmsearch1:{query}",
                    "--get-url",
                    "-f", "bestaudio",
                    "--no-warnings",
                    "--no-playlist",
                    "--quiet",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
                check=True,
            )
            url = result.stdout.decode().strip().splitlines()[0] if result.stdout else ""
            if not url:
                log.warning(f"[music] yt-dlp returned no URL for: {query!r}")
                return None
            return url
        except subprocess.TimeoutExpired:
            log.warning(f"[music] yt-dlp timed out resolving {query!r}")
        except subprocess.CalledProcessError as e:
            log.warning(
                f"[music] yt-dlp failed for {query!r}: "
                f"{e.stderr.decode(errors='ignore')[:200]}"
            )
        except Exception as e:
            log.error(f"[music] yt-dlp resolve error: {e}")
        return None

    # ------------------------------------------------------------------ #
    # lifecycle
    # ------------------------------------------------------------------ #
    def is_playing(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def wait(self) -> None:
        """Block until playback finishes (or is stopped)."""
        if self._proc is None:
            return
        try:
            self._proc.wait()
        except KeyboardInterrupt:
            self.stop()
        finally:
            self._proc = None

    def stop(self) -> None:
        """Kill the active mpv process, if any."""
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None

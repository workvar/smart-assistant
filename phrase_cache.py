"""
Phrase cache — pre-renders fixed phrases to WAV at a stable location so
each utterance during the main loop skips Piper's subprocess-startup
cost AND so the rendering survives across reboots.

Cache files live in `voice_cache/` next to this module. Each WAV is
named after the SHA-1 of its phrase text — so unchanged phrases are
reused indefinitely; edited phrases produce new files (old ones can be
swept by prerender_voices.py --clean).

Cache misses (e.g. dynamic server responses) silently fall through to
live TTS, so callers can use `say()` uniformly.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Iterable

import tts as tts_engine

log = logging.getLogger("maya-client")

CACHE_DIR = Path(__file__).parent / "voice_cache"


def phrase_filename(phrase: str) -> str:
    """Stable filename for a given phrase. Same phrase → same file forever."""
    h = hashlib.sha1(phrase.encode("utf-8")).hexdigest()[:16]
    return f"{h}.wav"


class PhraseCache:
    """Maps phrase string → pre-rendered WAV path (persistent across runs)."""

    # A WAV header alone is 44 bytes; treat anything ≤ this as a failed render.
    _MIN_VALID_BYTES = 100

    def __init__(self, cache_dir: Path = CACHE_DIR):
        self._dir = cache_dir
        self._dir.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, Path] = {}

    # ------------------------------------------------------------------ #
    # population
    # ------------------------------------------------------------------ #
    def prerender(self, phrases: Iterable[str]) -> tuple[int, int]:
        """Render each phrase if its WAV doesn't already exist on disk.

        Returns (reused, rendered) counts so callers can report timing.
        """
        unique = [p for p in dict.fromkeys(phrases) if p]
        if not unique:
            return (0, 0)

        reused = 0
        rendered = 0
        for phrase in unique:
            path = self._dir / phrase_filename(phrase)
            if self._is_valid_cache(path):
                self._cache[phrase] = path
                reused += 1
                continue
            if tts_engine.synthesize_to_wav(phrase, path):
                self._cache[phrase] = path
                rendered += 1
            else:
                log.warning(f"Could not pre-render phrase: {phrase!r}")

        log.info(
            f"Phrase cache: {reused} reused, {rendered} newly rendered "
            f"({self._dir})"
        )
        return (reused, rendered)

    def load_existing(self, phrases: Iterable[str]) -> int:
        """Map phrases to already-cached files without rendering anything.

        Used at client startup so we trust whatever prerender_voices.py
        produced previously and never block the main loop on Piper.
        Returns the count of phrases that resolved to a valid cache file.
        """
        loaded = 0
        for phrase in dict.fromkeys(phrases):
            if not phrase:
                continue
            path = self._dir / phrase_filename(phrase)
            if self._is_valid_cache(path):
                self._cache[phrase] = path
                loaded += 1
        return loaded

    def _is_valid_cache(self, path: Path) -> bool:
        return path.exists() and path.stat().st_size > self._MIN_VALID_BYTES

    # ------------------------------------------------------------------ #
    # playback
    # ------------------------------------------------------------------ #
    def has(self, phrase: str) -> bool:
        return phrase in self._cache

    def play(self, phrase: str) -> None:
        """Play the cached WAV. Caller should check `has()` first."""
        tts_engine.play_wav_blocking(self._cache[phrase])

    # ------------------------------------------------------------------ #
    # maintenance
    # ------------------------------------------------------------------ #
    def cleanup(self) -> None:
        """No-op. The cache is persistent — kept for API compatibility."""
        return

    def prune_orphans(self, current_phrases: Iterable[str]) -> int:
        """Delete WAVs that don't match any current phrase. Returns count."""
        wanted = {phrase_filename(p) for p in current_phrases if p}
        removed = 0
        for f in self._dir.glob("*.wav"):
            if f.name not in wanted:
                try:
                    f.unlink()
                    removed += 1
                except OSError:
                    pass
        return removed

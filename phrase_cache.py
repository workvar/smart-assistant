"""
Phrase cache — pre-renders fixed phrases to WAV at startup so each
utterance during the main loop skips Piper's subprocess-startup cost.

Cache misses (e.g. dynamic server responses) silently fall through to
live TTS, so callers can use `say()` uniformly.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Iterable

import tts as tts_engine

log = logging.getLogger("maya-client")


class PhraseCache:
    """Maps phrase string → pre-rendered WAV file path."""

    def __init__(self):
        self._cache: dict[str, Path] = {}
        self._tmpdir = Path(tempfile.mkdtemp(prefix="maya_phrases_"))

    def prerender(self, phrases: Iterable[str]) -> None:
        """Render each unique, uncached phrase once."""
        new = [p for p in dict.fromkeys(phrases) if p and p not in self._cache]
        if not new:
            return
        log.info(f"Pre-rendering {len(new)} phrase(s) to {self._tmpdir}...")
        ok = 0
        for phrase in new:
            path = self._tmpdir / f"phrase_{len(self._cache):03d}.wav"
            if tts_engine.synthesize_to_wav(phrase, path):
                self._cache[phrase] = path
                ok += 1
        log.info(f"Pre-rendered {ok}/{len(new)} phrase(s).")

    def has(self, phrase: str) -> bool:
        return phrase in self._cache

    def play(self, phrase: str) -> None:
        """Play the cached WAV. Caller should check `has()` first."""
        tts_engine.play_wav_blocking(self._cache[phrase])

    def cleanup(self) -> None:
        shutil.rmtree(self._tmpdir, ignore_errors=True)

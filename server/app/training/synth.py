"""Synthetic speech for training: many voices saying positives and negatives.

Kokoro ships dozens of voices; every English one is used so the model hears
many speakers. On a Mac without Kokoro, the system `say` voices are used.
"""
from __future__ import annotations

import logging
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Callable

import numpy as np

from ..audio.pcm import decode_audio_file

if TYPE_CHECKING:
    from ..speech.tts import TtsService

log = logging.getLogger("smart_assistant.training")
_MAC_VOICES = ["Samantha", "Alex", "Daniel", "Karen", "Moira", "Rishi", "Tessa", "Fred"]


def english_voices(tts: "TtsService") -> list[str]:
    return [v for v in tts.voices() if v[:2] in ("af", "am", "bf", "bm")]


def render_many(tts: "TtsService", texts: list[str], count: int,
                progress: Callable[[int], None] | None = None) -> list[np.ndarray]:
    """Render `count` clips cycling through texts, voices and speeds."""
    voices = english_voices(tts)
    speeds = [0.85, 0.95, 1.0, 1.1, 1.2]
    clips: list[np.ndarray] = []
    for i in range(count):
        text = texts[i % len(texts)]
        try:
            if voices:
                pcm = tts.synth_16k(text, voices[(i * 7) % len(voices)], speeds[i % len(speeds)])
            elif platform.system() == "Darwin" and shutil.which("say"):
                pcm = _say(text, _MAC_VOICES[i % len(_MAC_VOICES)], 150 + 15 * (i % 5))
            else:
                raise RuntimeError("no TTS voices available for synthetic samples")
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.debug("synth %r failed: %s", text, exc)
            continue
        if pcm.size > 1600:
            clips.append(pcm)
        if progress:
            progress(i + 1)
    return clips


def _say(text: str, voice: str, rate: int) -> np.ndarray:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "s.wav"
        subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", str(out),
                        "--data-format=LEI16@16000", text], check=True, capture_output=True)
        return decode_audio_file(out.read_bytes())

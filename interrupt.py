"""
Wake-word interrupt during TTS playback.

Lets Maya be cut off mid-sentence: while she's speaking, this helper
listens on the mic for the wake word in a background loop and, on
detection, terminates the active TTS subprocess so the main loop can
jump straight back into recording the user's next query.

Kept deliberately small — `client.py` calls `speak_with_interrupt()`
in place of a normal `speaker.say()` whenever the response should be
interruptible.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

import numpy as np

import tts as tts_engine

log = logging.getLogger("maya-client")


def speak_with_interrupt(
    speak_fn: Callable[[], None],
    stream,
    wake_detect,
    chunk_size: int,
    debug: bool = False,
) -> bool:
    """Run `speak_fn()` while watching the mic for the wake word.

    Returns True if the wake word fired during playback (in which case
    `tts_engine.stop_playback()` was already called and `speak_fn` was
    cut short), False if speech finished normally.

    `wake_detect` must be the same WakeWordDetector instance the main
    loop uses; we reset its internal state up-front so a stale
    activation from the prior turn doesn't immediately trip.
    """
    interrupted = threading.Event()

    def _runner() -> None:
        try:
            speak_fn()
        except Exception as e:
            log.error(f"speak_fn failed during interruptible playback: {e}")

    # Clear leftover wake-word state before listening.
    try:
        wake_detect.model.reset()
    except Exception:
        pass

    t = threading.Thread(target=_runner, daemon=True)
    t.start()

    while t.is_alive():
        try:
            raw = stream.read(chunk_size, exception_on_overflow=False)
        except Exception as e:
            log.warning(f"Mic read failed during interrupt-listen: {e}")
            break
        audio = np.frombuffer(raw, dtype=np.int16)
        if wake_detect.process(audio, debug=debug):
            log.info("Wake word detected during playback — interrupting Maya.")
            tts_engine.stop_playback()
            interrupted.set()
            break

    # Wait for the speech thread to finish (it should exit quickly once
    # the underlying aplay/piper subprocesses are killed).
    t.join(timeout=2.0)
    return interrupted.is_set()

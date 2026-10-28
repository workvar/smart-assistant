"""
Wake-word interrupt during TTS playback.

Lets Maya be cut off mid-sentence: while she's speaking, this helper
listens on the mic for the wake word in a background loop and, on
detection, terminates the active TTS subprocess so the main loop can
jump straight back into recording the user's next query.

Two simple anti-echo measures are baked in so Maya doesn't trigger
herself by saying her own wake phrase:

  * Discard the first `ECHO_SKIP_MS` of mic audio after playback
    starts — that's where the speaker's leading edge bleeds in
    loudest.
  * Temporarily raise `wake_detect.threshold` by `THRESHOLD_BOOST`
    while speaking, restoring it afterward. Real user speech close
    to the mic still clears the bumped threshold; a faint, processed
    echo of Maya's own voice usually doesn't.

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

# Drop this much mic audio at the start of playback to dodge the
# strongest part of the speaker's leading-edge echo.
ECHO_SKIP_MS = 300

# Add this to the wake-word threshold while speaking. Capped at 0.95 so
# detection is still possible for users with a well-trained model.
THRESHOLD_BOOST = 0.15


def speak_with_interrupt(
    speak_fn: Callable[[], None],
    stream,
    wake_detect,
    chunk_size: int,
    sample_rate: int = 16000,
    debug: bool = False,
    stop_fn: Callable[[], None] | None = None,
) -> bool:
    """Run `speak_fn()` while watching the mic for the wake word.

    Returns True if the wake word fired during playback (in which case
    the playback was killed and `speak_fn` was cut short), False if
    `speak_fn` finished normally.

    `wake_detect` must be the same WakeWordDetector instance the main
    loop uses; we reset its internal state up-front so a stale
    activation from the prior turn doesn't immediately trip.

    `stop_fn` is the callback used to kill the in-flight playback when
    the wake word fires. Defaults to `tts_engine.stop_playback()` for
    TTS playback; pass `music_player.stop` to use the same machinery
    for the YouTube Music command.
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

    # Raise the threshold for the duration of playback so Maya's own
    # voice (low-amplitude, room-reverbed) is unlikely to trip it,
    # while a clear nearby user voice still does.
    original_threshold = getattr(wake_detect, "threshold", None)
    if original_threshold is not None:
        wake_detect.threshold = min(0.95, original_threshold + THRESHOLD_BOOST)
        log.debug(
            f"Wake threshold boosted {original_threshold:.2f} → "
            f"{wake_detect.threshold:.2f} during playback"
        )

    # Number of leading chunks to discard to skip the echo onset.
    chunk_ms = (chunk_size / sample_rate) * 1000.0
    skip_chunks = max(0, int(ECHO_SKIP_MS / chunk_ms)) if chunk_ms > 0 else 0

    t = threading.Thread(target=_runner, daemon=True)
    t.start()

    try:
        chunks_seen = 0
        while t.is_alive():
            try:
                raw = stream.read(chunk_size, exception_on_overflow=False)
            except Exception as e:
                log.warning(f"Mic read failed during interrupt-listen: {e}")
                break

            chunks_seen += 1
            if chunks_seen <= skip_chunks:
                continue  # echo onset — drain but don't analyse

            audio = np.frombuffer(raw, dtype=np.int16)
            if wake_detect.process(audio, debug=debug):
                log.info("Wake word detected during playback — interrupting Maya.")
                try:
                    if stop_fn is not None:
                        stop_fn()
                    else:
                        tts_engine.stop_playback()
                except Exception as e:
                    log.warning(f"stop_fn raised during interrupt: {e}")
                interrupted.set()
                break

        # Wait for the speech thread to finish (it should exit quickly
        # once the underlying aplay/piper subprocesses are killed).
        t.join(timeout=2.0)
    finally:
        if original_threshold is not None:
            wake_detect.threshold = original_threshold

    return interrupted.is_set()

"""
Policy for what the user hears between "I stopped talking" and "Maya starts
answering".

The old behaviour ran on the WebSocket receive loop: the moment we sent
`end_of_speech` we synchronously spoke a "Checking..." phrase, which took
about a second, and only then started the wait tone. That cost was paid on
*every* turn — including turns where the server was ready to speak in 400 ms.
The acknowledgement meant to cover a wait was itself creating one.

This module moves both cues onto a background thread and makes them lazy:

    t+0ms    user stops speaking, nothing plays
    t+450ms  still waiting → speak the acknowledgement phrase
    t+1.6s   still waiting → fade in the ambient bed underneath
    any time server audio arrives → cancel everything immediately

So a fast turn is silent and then simply answers, which reads as
instantaneous. Only genuinely slow turns hear a cue, which is the only time
a cue was ever wanted.
"""
from __future__ import annotations

import logging
import threading

import tts as tts_engine

log = logging.getLogger("maya-client")


class WaitCue:
    """Deferred, cancellable acknowledgement + ambient bed."""

    # Below this, a cue is more distracting than the silence it replaces.
    ACK_DELAY_SECS = 0.45
    # Gap after the acknowledgement finishes before the bed fades in.
    BED_DELAY_SECS = 0.35

    def __init__(self, speaker, thinking, ack_phrase_fn):
        """
        Args:
          speaker: object with `.say(text)` (blocking).
          thinking: ThinkingSound-like object with `.start()` / `.stop()`.
          ack_phrase_fn: zero-arg callable returning the phrase to speak.
                         Called at speak time so the phrase can rotate.
        """
        self._speaker = speaker
        self._thinking = thinking
        self._ack_phrase_fn = ack_phrase_fn
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._ack_playing = False

    # ------------------------------------------------------------------ #
    def _run(self) -> None:
        # Phase 1 — wait out the fast turns.
        if self._stop.wait(self.ACK_DELAY_SECS):
            return

        # Phase 2 — acknowledge. Blocking, but on this thread only.
        try:
            self._ack_playing = True
            self._speaker.say(self._ack_phrase_fn())
        except Exception as e:
            log.debug(f"Wait-cue acknowledgement failed: {e}")
        finally:
            self._ack_playing = False
        if self._stop.is_set():
            return

        # Phase 3 — still nothing back; settle into the ambient bed.
        if self._stop.wait(self.BED_DELAY_SECS):
            return
        try:
            self._thinking.start()
        except Exception as e:
            log.debug(f"Wait-cue ambient bed failed: {e}")

    # ------------------------------------------------------------------ #
    def begin(self) -> None:
        """Arm the cues. Returns immediately — never blocks the caller."""
        self.end()  # clear any previous turn's state
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def end(self) -> None:
        """Cancel and silence everything. Safe to call repeatedly."""
        self._stop.set()
        # If the acknowledgement is mid-playback, cut it — the reply is
        # about to start and the two must not overlap.
        if self._ack_playing:
            try:
                tts_engine.stop_playback()
            except Exception:
                pass
        try:
            self._thinking.stop()
        except Exception:
            pass
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

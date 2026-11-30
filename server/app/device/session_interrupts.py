"""Interruptions for DeviceSession: talking while the assistant thinks or speaks."""
from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING


from ..audio.pcm import SAMPLE_RATE
from .protocol import msg
from .states import State
from .utterance import Origin
from ..wake.detector import WakeHit

if TYPE_CHECKING:
    from .session import DeviceSession


class InterruptMixin:
    def _interrupt_thinking(self: "DeviceSession", start: int) -> None:
        """User spoke again before the answer started: merge or replace."""
        self._cancel("turn", "spec")
        self.emit_turn(self.turn_id, "interrupted_while_thinking")
        origin = Origin("add_to", self._question, previous_audio=self._first_utterance)
        self._start_listening(start, origin, speech_already=True)

    async def _check_barge_in(self: "DeviceSession", start: int) -> None:
        cfg = self.cfg.barge_in
        self.link.send(msg("duck", level=cfg.duck_level, ms=80))
        self.emit_turn(self.turn_id, "barge_in_candidate")
        await asyncio.sleep(0.45)  # let a few more words arrive
        audio = self.pipeline.clean.read(start, None)
        result = await self.s.asr.atranscribe(audio) if self.s.asr.ready else None
        text = result.text if result else ""
        if not text.strip() or self.echo.is_echo(text):
            self.link.send(msg("unduck", ms=200))
            self.emit_turn(self.turn_id, "barge_in_rejected", heard=text,
                           reason="echo" if text.strip() else "no words")
            return
        self._confirm_barge_in(start - self._preroll() // 2, speech_already=True)

    async def _barge_in_by_wake(self: "DeviceSession", hit: WakeHit) -> None:
        audio = self.pipeline.raw.read(hit.end_sample - int(2.0 * SAMPLE_RATE), hit.end_sample)
        verdict = await self.s.verifier.verify(audio, self.cfg.wake.verify_min_score,
                                               recently_spoken=self.echo.recent_text())
        if verdict.accepted or not self.cfg.wake.verify:
            self._confirm_barge_in(hit.end_sample, speech_already=False)
        else:
            self.emit_turn(self.turn_id, "wake_rejected", heard=verdict.transcript, reason=verdict.reason)

    def _confirm_barge_in(self: "DeviceSession", start: int, speech_already: bool) -> None:
        if self.state != State.SPEAKING:
            return
        heard = self._last_result.heard_text() if self._last_result else ""
        question = self._question
        self._cancel("turn")
        self.playback.stop()
        self.link.send(msg("unduck", ms=0))
        if self._last_result is not None:
            self.memory.add(question, heard, interrupted=True)
        self.echo.clear()
        self.emit_turn(self.turn_id, "barge_in", heard_so_far=heard)
        self._start_listening(start, Origin("barge_in", question, heard), speech_already=speech_already)


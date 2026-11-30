"""The per-device state machine.

Every 32 ms mic frame from the Pi passes through `on_audio`. Depending on the
state it feeds the wake detector, the endpointer or the barge-in detector.
Slow work (verification, recognition, the answer) runs in tasks, so frames are
never blocked and an interruption can cancel whatever is in flight.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import time
from typing import TYPE_CHECKING, Optional

import numpy as np

from ..audio.pcm import SAMPLE_RATE
from ..dialog.history import ConversationMemory
from ..speech.echo_guard import EchoGuard
from ..wake.detector import WakeDetector
from .barge_in import BargeInDetector
from .capture import CaptureEvent, UtteranceCapture
from .link import DeviceLink
from .pipeline import AudioPipeline, Frame
from .playback import Playback
from .protocol import msg
from .recorder import SampleRecorder
from .session_interrupts import InterruptMixin
from .session_training import TrainingMixin
from .session_wake import WakeMixin
from .states import WAKE_ARMED, State
from .turn import TurnResult, TurnRunner
from .utterance import Origin, Plan, plan_for

if TYPE_CHECKING:
    from ..services import Services

log = logging.getLogger("smart_assistant.session")
_turn_ids = itertools.count(1)


class DeviceSession(WakeMixin, InterruptMixin, TrainingMixin):
    def __init__(self, device_id: str, services: "Services", link: DeviceLink,
                 detector_loader=None, vad_factory=None):
        self.id = device_id
        self.s = services
        self.link = link
        vad_factory = vad_factory or services.vad_factory
        kwargs = {"vad_factory": vad_factory} if vad_factory else {}
        self.pipeline = AudioPipeline(lambda: services.settings.current.audio, **kwargs)
        self.playback = Playback(link)
        self.echo = EchoGuard()
        self.memory = ConversationMemory(services.config.max_history_turns,
                                         lambda: services.settings.current.device.session_reset_s)
        self.barge = BargeInDetector(self.pipeline.levels)
        self.runner = TurnRunner(services, self)
        self.state = State.IDLE
        self.turn_id = ""
        self.connected_at = time.time()
        self.last_seen = time.time()
        self.rtt_ms: Optional[float] = None
        self.stats: dict = {}
        self.wake_model = None
        self.detector: Optional[WakeDetector] = None
        self._detector_loader = detector_loader or services.wake_loader
        self._detector_key: tuple = ()
        self._loading_detector = False
        self.capture: Optional[UtteranceCapture] = None
        self._origin = Origin("wake")
        self._tasks: dict[str, asyncio.Task] = {}
        self._pending_end: Optional[CaptureEvent] = None
        self._verified = True
        self._wake_prev = State.IDLE
        self._spec: Optional[tuple[int, asyncio.Task]] = None
        self._speech_run = 0
        self._last_result: Optional[TurnResult] = None
        self._question = ""
        self._first_utterance: Optional[tuple[int, int]] = None
        self.recorder: Optional[SampleRecorder] = None

    # ------------------------------------------------------------ lifecycle
    @property
    def cfg(self):
        return self.s.settings.current

    def start(self) -> None:
        self.link.send(msg("volume", level=self.cfg.device.volume))
        self.set_state(State.IDLE)
        self.refresh_detector()

    async def close(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        if self.recorder is not None:
            self.recorder.cancel()

    def _spawn(self, name: str, coro) -> asyncio.Task:
        old = self._tasks.get(name)
        if old is not None and not old.done():
            old.cancel()
        task = asyncio.create_task(coro, name=f"{self.id}:{name}")
        self._tasks[name] = task
        task.add_done_callback(self._task_done)
        return task

    def _cancel(self, *names: str) -> None:
        for name in names:
            task = self._tasks.pop(name, None)
            if task is not None and not task.done():
                task.cancel()

    def _task_done(self, task: asyncio.Task) -> None:
        if task.cancelled() or task.exception() is None:
            return
        log.error("task %s failed", task.get_name(), exc_info=task.exception())
        # Only failures in the main path end the turn; a failed speculative
        # transcription or barge-in check just falls back to the normal path.
        if task.get_name().split(":")[-1] in ("turn", "verify"):
            self.emit_turn(self.turn_id, "error", error=str(task.exception()))
            self.link.send(msg("cue", name="error"))
            self.playback.stop()
            self.set_state(State.IDLE)
        elif task.get_name().endswith(":barge"):
            self.link.send(msg("unduck", ms=200))

    # ------------------------------------------------------------ outputs
    def set_state(self, state: State, detail: str = "") -> None:
        changed = state != self.state
        self.state = state
        self.link.send(msg("state", state=state.value, turn_id=self.turn_id, detail=detail))
        if changed or detail:
                self.s.bus.publish("device", "state", {"state": state.value, "detail": detail},
                               device_id=self.id, turn_id=self.turn_id)

    def emit_turn(self, turn_id: str, event: str, /, **data) -> None:
        self.s.bus.publish("turn", event, data, device_id=self.id, turn_id=turn_id)

    def cue(self, name: str) -> None:
        if self.cfg.device.earcons or name.startswith(("sample", "record")):
            self.link.send(msg("cue", name=name))

    # ------------------------------------------------------------ inputs
    def on_message(self, data: dict) -> None:
        self.last_seen = time.time()
        kind = data.get("type")
        if kind == "playback":
            self.playback.on_report(int(data.get("stream_id", 0)), str(data.get("event", "")))
        elif kind == "pong":
            sent = float(data.get("t", 0))
            self.rtt_ms = round((time.time() - sent) * 1000, 1) if sent else None
        elif kind == "stats":
            self.stats = {k: v for k, v in data.items() if k != "type"}

    def on_audio(self, seq: int, pcm: np.ndarray) -> None:
        self.last_seen = time.time()
        self.pipeline.track_seq(seq)
        for frame in self.pipeline.push(pcm):
            self._on_frame(frame)

    def _on_frame(self, f: Frame) -> None:
        if self.recorder is not None:
            self.recorder.feed(f)
            return
        hit = None
        if self.state in WAKE_ARMED and self.detector is not None:
            wake_in = f.clean if self.cfg.audio.wake_uses_denoised else f.filtered
            hit = self.detector.process(wake_in, f.vad, f.end, speaking=self.state == State.SPEAKING)

        if self.state == State.IDLE:
            if hit:
                self._on_wake(hit)
        elif self.state == State.FOLLOW_UP:
            if hit:
                self._on_wake(hit)
            elif self._sustained_speech(f, self.cfg.listen.speech_threshold, 200):
                start = f.end - self._speech_run - self._preroll()
                self._start_listening(start, Origin("follow_up"), speech_already=True)
        elif self.state in (State.WAKING, State.LISTENING):
            self._feed_capture(f)
        elif self.state == State.THINKING:
            if hit:
                self._interrupt_thinking(hit.end_sample)
            elif self.cfg.barge_in.enabled and self._sustained_speech(
                    f, self.cfg.listen.speech_threshold, self.cfg.barge_in.min_speech_ms):
                self._interrupt_thinking(f.end - self._speech_run - self._preroll())
        elif self.state == State.SPEAKING:
            if hit:
                self._spawn("barge", self._barge_in_by_wake(hit))
            elif self.cfg.barge_in.enabled and "barge" not in self._live_tasks():
                start = self.barge.feed(f.vad, f.level_db, f.end, len(f.raw), self.cfg.barge_in)
                if start is not None:
                    self._spawn("barge", self._check_barge_in(start))

    def _live_tasks(self) -> set[str]:
        return {k for k, t in self._tasks.items() if not t.done()}

    def _sustained_speech(self, f: Frame, threshold: float, ms: float) -> bool:
        self._speech_run = self._speech_run + len(f.raw) if f.vad >= threshold else 0
        return self._speech_run >= ms * SAMPLE_RATE / 1000

    def _preroll(self) -> int:
        return int(self.cfg.listen.preroll_ms * SAMPLE_RATE / 1000)

    def _new_turn(self) -> str:
        self.turn_id = f"t{next(_turn_ids)}"
        return self.turn_id

    # ------------------------------------------------------------ listening
    def _start_listening(self, start: int, origin: Origin, waking: bool = False,
                         speech_already: bool = False) -> None:
        self._cancel("follow_up", "spec")
        self._spec = None
        self._speech_run = 0
        self._origin = origin
        self._pending_end = None
        self._verified = not waking
        self.capture = UtteranceCapture(start, self.cfg.listen, speech_already=speech_already,
                                        after_wake=origin.mode == "wake" or waking)
        if not self.turn_id or origin.mode != "wake":
            self._new_turn()
        self.set_state(State.WAKING if waking else State.LISTENING, detail=origin.mode)
        if not waking and origin.mode != "wake":
            self.emit_turn(self.turn_id, "listening", via=origin.mode)

    def _feed_capture(self, f: Frame) -> None:
        cap = self.capture
        if cap is None:
            return
        event = cap.feed(f.vad, f.end, len(f.raw))
        if event == CaptureEvent.SPEECH_START:
            self.emit_turn(self.turn_id, "speech_started")
        elif event == CaptureEvent.PAUSE:
            self._speculate(cap)
        elif event in (CaptureEvent.END, CaptureEvent.TOO_LONG, CaptureEvent.NO_SPEECH):
            if not self._verified:
                self._pending_end = event  # resolved once the wake word is confirmed
            elif event == CaptureEvent.NO_SPEECH:
                self._no_speech()
            else:
                self._end_capture()

    def _no_speech(self) -> None:
        self.emit_turn(self.turn_id, "no_speech")
        self.capture = None
        self.cue("listen_end")
        self.set_state(State.IDLE)

    def _speculate(self, cap: UtteranceCapture) -> None:
        end = cap.last_speech
        audio = self.pipeline.clean.read(cap.start, end + int(0.2 * SAMPLE_RATE))
        if not self.s.asr.ready or len(audio) < int(0.4 * SAMPLE_RATE):
            return

        async def run():
            result = await self.s.asr.atranscribe(audio)
            if self.capture is cap:
                cap.note_partial(result.text)
            return result

        self._spec = (end, self._spawn("spec", run()))

    def _end_capture(self) -> None:
        cap = self.capture
        if cap is None:
            return
        self.capture = None
        end = cap.end or cap.last_speech
        self._question = ""
        self._speech_run = 0
        self.set_state(State.THINKING)
        self.emit_turn(self.turn_id, "listening_done", seconds=round((end - cap.start) / SAMPLE_RATE, 2))
        begin = cap.start
        if cap.speech_start is not None:
            begin = max(cap.start, cap.speech_start - self._preroll())
        self._spawn("turn", self._handle(begin, end, self._origin, self.turn_id))

    async def _transcribe(self, start: int, end: int) -> str:
        spec = self._spec
        if spec is not None and spec[0] >= end - int(0.15 * SAMPLE_RATE):
            try:
                result = await spec[1]
                self.emit_turn(self.turn_id, "asr", cached=True)
                return result.text
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        audio = self.pipeline.clean.read(start - int(0.1 * SAMPLE_RATE), end + int(0.25 * SAMPLE_RATE))
        result = await self.s.asr.atranscribe(audio)
        self.emit_turn(self.turn_id, "asr", cached=False)
        return result.text

    # ------------------------------------------------------------ the turn
    async def _handle(self, start: int, end: int, origin: Origin, turn_id: str) -> None:
        first_start = origin.previous_audio[0] if origin.previous_audio else start
        self._first_utterance = (first_start, end)
        text = await self._transcribe(start, end)
        if origin.mode == "add_to" and not origin.previous_question and origin.previous_audio:
            # Interrupted before the first request was even transcribed.
            first = await self.s.asr.atranscribe(self.pipeline.clean.read(*origin.previous_audio))
            origin = Origin("add_to", first.text)
        self.emit_turn(turn_id, "transcript", text=text, via=origin.mode)
        plan = await plan_for(self.s, text, origin)
        if plan.relation:
            self.emit_turn(turn_id, "interrupt_classified" if origin.mode in ("barge_in", "add_to")
                           else "intent", kind=plan.relation)
        await self._execute(plan, turn_id)

    async def _execute(self, plan: Plan, turn_id: str) -> None:
        if plan.action == "ignore":
            self._enter_follow_up() if self._last_result else self.set_state(State.IDLE)
            return
        if plan.action == "unclear":
            await self._say(turn_id, self.s.phrase("unclear"), remember=False)
            return
        if plan.action == "stop":
            self.cue("stop_ack")
            self._enter_follow_up()
            return
        if plan.action == "repeat" and self._last_result and self._last_result.answer:
            await self._say(turn_id, self._last_result.answer, remember=False)
            return
        if plan.action == "quick":
            await self._say(turn_id, plan.reply, question=plan.question)
            return
        self._question = plan.question
        result = TurnResult(plan.question)
        self._last_result = result
        await self.runner.answer(turn_id, plan.question, plan.note, result)
        self._finish_turn(turn_id, result)

    async def _say(self, turn_id: str, text: str, remember: bool = True, question: str = "") -> None:
        result = TurnResult(question or text)
        await self.runner.speak_text(turn_id, text, result)
        if remember:
            self._last_result = result
            self.memory.add(result.question, text)
        self._finish_turn(turn_id, result, remember=False)

    def _finish_turn(self, turn_id: str, result: TurnResult, remember: bool = True) -> None:
        if remember:
            self.memory.add(result.question, result.answer.strip())
        self.emit_turn(turn_id, "turn_done", answer=result.answer.strip())
        self._enter_follow_up()

    async def on_speaking(self, turn_id: str) -> None:
        self.barge.reset()
        self.set_state(State.SPEAKING)

    def _enter_follow_up(self) -> None:
        seconds = self.cfg.listen.follow_up_s
        if seconds <= 0:
            self.set_state(State.IDLE)
            return
        self.set_state(State.FOLLOW_UP)
        self._speech_run = 0

        async def expire():
            await asyncio.sleep(seconds)
            if self.state == State.FOLLOW_UP:
                self.set_state(State.IDLE)

        self._spawn("follow_up", expire())

    # ------------------------------------------------------------ admin
    def snapshot(self) -> dict:
        return {
            "id": self.id, "state": self.state.value, "turn_id": self.turn_id,
            "connected_at": self.connected_at, "last_seen": self.last_seen,
            "rtt_ms": self.rtt_ms, "level_db": round(self.pipeline.levels.level_db, 1),
            "noise_floor_db": round(self.pipeline.levels.floor_db, 1),
            "dropped_frames": self.pipeline.dropped, "stats": self.stats,
            "wake_model": self.wake_model.name if self.wake_model else None,
            "wake_scores": self.detector.last_scores if self.detector else {},
            "history_turns": len(self.memory),
        }

    async def say(self, text: str) -> None:
        """Speak arbitrary text (admin test button)."""
        if self.state not in (State.IDLE, State.FOLLOW_UP):
            raise RuntimeError(f"device is busy ({self.state.value})")
        self._new_turn()
        self.set_state(State.THINKING)
        self._spawn("turn", self._say(self.turn_id, text, remember=False))

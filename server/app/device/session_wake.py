"""Wake word handling for DeviceSession: model loading and two-stage detection."""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING


from ..audio.pcm import SAMPLE_RATE
from ..wake.detector import WakeDetector, WakeHit
from .capture import CaptureEvent
from .states import State
from .utterance import Origin

if TYPE_CHECKING:
    from .session import DeviceSession

log = logging.getLogger("smart_assistant.session")


class WakeMixin:
    def refresh_detector(self: "DeviceSession") -> None:
        """(Re)load the wake model when the registry or settings changed."""
        info = self.s.wake_models.resolve(self.cfg.wake.active_model)
        key = (info.id if info else None, self.s.wake_models.version)
        if key == self._detector_key or self._loading_detector:
            return
        self._detector_key = key
        if info is None:
            self.detector, self.wake_model = None, None
            self.s.bus.publish("device", "wake_model_missing", {}, device_id=self.id)
            return
        self._loading_detector = True
        self._spawn("load_detector", self._load_detector(info))

    async def _load_detector(self: "DeviceSession", info) -> None:
        try:
            kwargs = {"loader": self._detector_loader} if self._detector_loader else {}
            settings = lambda: self.s.settings.current.wake  # noqa: E731
            self.detector = await asyncio.to_thread(WakeDetector, [info.path], settings, **kwargs)
            self.wake_model = info
            self.s.bus.publish("device", "wake_model_loaded", {"model": info.name}, device_id=self.id)
        except Exception as exc:  # noqa: BLE001
            log.error("wake model %s failed to load: %s", info.path, exc)
            self.s.bus.publish("device", "wake_model_error", {"error": str(exc)}, device_id=self.id)
        finally:
            self._loading_detector = False

    def _on_wake(self: "DeviceSession", hit: WakeHit) -> None:
        self._cancel("follow_up")
        self._new_turn()
        self.emit_turn(self.turn_id, "wake_detected", model=hit.model, score=round(hit.score, 3))
        self._wake_prev = self.state
        self.memory.touch()
        self._start_listening(hit.end_sample, Origin("wake"), waking=True)
        if self.cfg.wake.verify:
            self._spawn("verify", self._verify(hit))
        else:
            self._wake_confirmed()

    async def _verify(self: "DeviceSession", hit: WakeHit) -> None:
        audio = self.pipeline.raw.read(hit.end_sample - int(2.0 * SAMPLE_RATE), hit.end_sample)
        verdict = await self.s.verifier.verify(audio, self.cfg.wake.verify_min_score)
        self.emit_turn(self.turn_id, "wake_verified" if verdict.accepted else "wake_rejected",
                       heard=verdict.transcript, score=round(verdict.score, 2), reason=verdict.reason)
        if verdict.accepted:
            self._wake_confirmed()
            return
        self.capture = None
        self._pending_end = None
        self.set_state(State.FOLLOW_UP if self._wake_prev == State.FOLLOW_UP else State.IDLE)

    def _wake_confirmed(self: "DeviceSession") -> None:
        self._verified = True
        self.set_state(State.LISTENING)
        self.cue("wake")
        pending, self._pending_end = self._pending_end, None
        if pending == CaptureEvent.NO_SPEECH:
            self._no_speech()
        elif pending is not None:
            self._end_capture()


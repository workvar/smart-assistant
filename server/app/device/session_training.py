"""Training sample capture for DeviceSession, with beeps and LED feedback."""
from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import numpy as np

from .protocol import msg
from .recorder import SampleRecorder
from .states import State

if TYPE_CHECKING:
    from .session import DeviceSession


class TrainingMixin:
    async def record_sample(self: "DeviceSession", mode: str, seconds: float) -> np.ndarray:
        """Record from this device's mic with audible and visible cues."""
        if self.recorder is not None:
            raise RuntimeError("already recording on this device")
        if self.state not in (State.IDLE, State.FOLLOW_UP):
            raise RuntimeError(f"device is busy ({self.state.value})")
        self._cancel("follow_up")
        self.set_state(State.TRAINING, detail=mode)
        self.cue("record_start")
        await asyncio.sleep(0.35)  # don't record the beep
        self.recorder = SampleRecorder(mode, seconds, self.cfg.listen.speech_threshold)
        try:
            return await asyncio.wait_for(self.recorder.future, timeout=seconds + 5)
        finally:
            self.recorder = None
            if self.detector is not None:
                self.detector.reset()
            self.set_state(State.IDLE)

    def feedback(self: "DeviceSession", ok: bool) -> None:
        self.cue("sample_ok" if ok else "sample_bad")
        self.link.send(msg("led", pattern="flash", color="green" if ok else "red", ms=700))


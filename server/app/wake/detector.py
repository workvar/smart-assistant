"""Stage one of wake detection: openWakeWord with runtime guards.

Guards against false triggers:
  * VAD gate: a frame only votes if Silero heard speech around it.
  * N-of-M voting: a lone spike on an unrelated word never fires.
  * Refractory period after every hit.
  * A stricter threshold while the assistant itself is speaking.
"""
from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

import numpy as np

from ..settings import WakeSettings
from .rechunk import Rechunker

log = logging.getLogger("smart_assistant.wake")

OWW_CHUNK = 1280  # 80 ms, required by openWakeWord


@dataclass(frozen=True)
class WakeHit:
    model: str
    score: float
    end_sample: int  # absolute ring-buffer index where the phrase ended


def load_oww_model(models: Sequence[str]):
    from openwakeword.model import Model

    return Model(wakeword_models=list(models), inference_framework="onnx")


class WakeDetector:
    def __init__(self, models: Sequence[str], settings: Callable[[], WakeSettings],
                 loader: Callable[[Sequence[str]], object] = load_oww_model):
        self.models = list(models)
        self._settings = settings
        self._model = loader(self.models) if self.models else None
        self._chunker = Rechunker(OWW_CHUNK)
        self._votes: dict[str, deque] = {}
        self._muted_until = 0.0
        self._vad_peak = 0.0
        self.last_scores: dict[str, float] = {}

    @property
    def ready(self) -> bool:
        return self._model is not None

    def reset(self) -> None:
        self._chunker.reset()
        self._votes.clear()
        self._vad_peak = 0.0
        if self._model is not None:
            try:
                self._model.reset()
            except Exception:  # noqa: BLE001
                pass

    def mute(self, seconds: float) -> None:
        self._muted_until = max(self._muted_until, time.monotonic() + seconds)

    def process(self, frame: np.ndarray, vad_prob: float, end_sample: int,
                speaking: bool = False) -> Optional[WakeHit]:
        """Feed one frame. Returns a hit when the phrase was just spoken."""
        if self._model is None:
            return None
        self._vad_peak = max(self._vad_peak, vad_prob)
        hit = None
        for block in self._chunker.push(frame):
            hit = self._score(block, end_sample, speaking) or hit
        return hit

    def _score(self, block: np.ndarray, end_sample: int, speaking: bool) -> Optional[WakeHit]:
        cfg = self._settings()
        scores = self._model.predict(block)  # type: ignore[union-attr]
        self.last_scores = {k: float(v) for k, v in scores.items()}
        voiced = self._vad_peak >= cfg.vad_gate
        self._vad_peak = 0.0
        if time.monotonic() < self._muted_until:
            return None

        threshold = min(0.98, cfg.threshold + (cfg.speaking_boost if speaking else 0.0))
        window = max(cfg.trigger_frames, cfg.trigger_window)
        for name, score in self.last_scores.items():
            votes = self._votes.get(name)
            if votes is None or votes.maxlen != window:
                votes = self._votes[name] = deque(maxlen=window)
            votes.append(voiced and score >= threshold)
            if sum(votes) >= cfg.trigger_frames:
                log.info("wake candidate %s score=%.2f votes=%d/%d", name, score,
                         sum(votes), len(votes))
                self.reset()
                self.mute(cfg.refractory_s)
                return WakeHit(name, score, end_sample)
        return None

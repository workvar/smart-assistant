"""Run wake word training in the background and report progress."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Optional

from . import trainer

if TYPE_CHECKING:
    from ..services import Services

log = logging.getLogger("smart_assistant.training")


@dataclass
class Job:
    id: str
    name: str
    phrases: list[str]
    status: str = "running"  # running | done | failed
    stage: str = "queued"
    progress: float = 0.0
    message: str = ""
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    model_id: Optional[str] = None
    metrics: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error: str = ""


class TrainingManager:
    def __init__(self, services: "Services"):
        self.s = services
        self.jobs: dict[str, Job] = {}
        self._task: Optional[asyncio.Task] = None

    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self, name: str, phrases: list[str], activate: bool = True) -> Job:
        if self.busy:
            raise RuntimeError("a training run is already in progress")
        phrases = [p.strip() for p in phrases if p.strip()] or self.s.wake_phrases
        job = Job(uuid.uuid4().hex[:8], name.strip() or phrases[0], phrases)
        self.jobs[job.id] = job
        self._task = asyncio.create_task(self._run(job, activate))
        return job

    def _report(self, job: Job, stage: str, fraction: float, message: str) -> None:
        job.stage, job.progress = stage, round(fraction, 3)
        if message:
            job.message = message
        self.s.bus.publish("training", "progress", asdict(job))

    async def _run(self, job: Job, activate: bool) -> None:
        samples = self.s.samples
        assert samples is not None
        inp = trainer.TrainingInput(
            name=job.name, phrases=job.phrases,
            real_positive=samples.accepted_audio("positive"),
            real_negative=samples.accepted_audio("negative"),
            background=samples.accepted_audio("background"),
            confusables=dict(self.s.profile.wake.confusables),  # type: ignore[attr-defined]
        )
        try:
            out = await asyncio.to_thread(trainer.run, inp, self.s.tts,
                                          lambda st, fr, m: self._report(job, st, fr, m))
            ev = out.evaluation
            metrics = {**asdict(ev), **out.counts}
            info = self.s.wake_models.add(out.onnx_path, job.name, job.phrases, metrics)
            job.model_id, job.metrics, job.warnings = info.id, metrics, out.warnings
            job.status = "done"
            if activate:
                self.s.settings.update({"wake": {"active_model": info.id,
                                                 "threshold": max(0.3, min(0.9, ev.threshold))}})
                if self.s.hub is not None:
                    self.s.hub.refresh_detectors()
        except Exception as exc:  # noqa: BLE001
            log.exception("training failed")
            job.status, job.error = "failed", str(exc)
        finally:
            job.finished_at = time.time()
            self.s.bus.publish("training", "finished", asdict(job))

"""Mutations for wake word samples, training and models."""
from __future__ import annotations

from typing import Optional

import strawberry
from strawberry.file_uploads import Upload
from strawberry.types import Info

from ..audio.pcm import decode_audio_file
from ..training.intake import intake
from ..training.samples import KINDS
from .context import services
from .types import Sample, TrainingJob

_RECORD_MODE = {"positive": ("speech", 4.0), "negative": ("speech", 6.0), "background": ("fixed", 10.0)}


def _check_kind(kind: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")


@strawberry.type
class TrainingMutations:
    @strawberry.mutation(description="Record one sample from the device mic, with beeps and LED feedback.")
    async def record_sample(self, info: Info, kind: str, device_id: Optional[str] = None,
                            seconds: Optional[float] = None) -> Sample:
        _check_kind(kind)
        s = services(info)
        session = s.hub.resolve(device_id)  # type: ignore[union-attr]
        mode, default_s = _RECORD_MODE[kind]
        pcm = await session.record_sample(mode, min(30.0, seconds or default_s))
        sample = await intake(s, pcm, kind, "device")
        session.feedback(sample.accepted)
        return Sample.of(sample)

    @strawberry.mutation(description="Add samples recorded in the browser or uploaded as files.")
    async def upload_samples(self, info: Info, kind: str, files: list[Upload],
                             source: str = "upload") -> list[Sample]:
        _check_kind(kind)
        s = services(info)
        out = []
        for f in files:
            pcm = decode_audio_file(await f.read())
            sample = await intake(s, pcm, kind, "browser" if source == "browser" else "upload",
                                  label=getattr(f, "filename", "") or "")
            out.append(Sample.of(sample))
        return out

    @strawberry.mutation
    def delete_sample(self, info: Info, id: str) -> bool:
        return services(info).samples.delete(id)  # type: ignore[union-attr]

    @strawberry.mutation(description="Override the automatic quality check.")
    def set_sample_accepted(self, info: Info, id: str, accepted: bool) -> Sample:
        return Sample.of(services(info).samples.set_accepted(id, accepted))  # type: ignore[union-attr]

    @strawberry.mutation
    def start_training(self, info: Info, name: str = "", phrases: Optional[list[str]] = None,
                       activate: bool = True) -> TrainingJob:
        s = services(info)
        job = s.trainer.start(name, phrases or [], activate)  # type: ignore[union-attr]
        return TrainingJob.of(job)

    @strawberry.mutation
    def activate_wake_model(self, info: Info, id: str) -> bool:
        s = services(info)
        model = s.wake_models.get(id)
        if model is None or not model.available:
            raise ValueError("model not found")
        patch: dict = {"active_model": id}
        suggested = (model.metrics or {}).get("threshold")
        if suggested:
            patch["threshold"] = max(0.3, min(0.9, float(suggested)))
        s.settings.update({"wake": patch})
        s.hub.refresh_detectors()  # type: ignore[union-attr]
        return True

    @strawberry.mutation
    def delete_wake_model(self, info: Info, id: str) -> bool:
        s = services(info)
        if s.settings.current.wake.active_model == id:
            s.settings.update({"wake": {"active_model": ""}})
        ok = s.wake_models.delete(id)
        s.hub.refresh_detectors()  # type: ignore[union-attr]
        return ok

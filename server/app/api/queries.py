"""GraphQL queries."""
from __future__ import annotations

from typing import Optional

import strawberry
from strawberry.types import Info

from .. import __version__
from ..settings import describe
from .context import services
from .convert import document_of, wake_model_of
from .types import (Device, Document, Event, Sample, SampleCount, SettingsPayload, SystemStatus,
                    TrainingJob, TrainingOverview, WakeModel, Chunk)

SAMPLE_TARGETS = {"positive": 40, "negative": 20, "background": 5}


@strawberry.type
class Query:
    @strawberry.field
    async def status(self, info: Info) -> SystemStatus:
        s = services(info)
        active = s.wake_models.resolve(s.settings.current.wake.active_model)
        return SystemStatus(
            version=__version__, asr_ready=s.asr.ready, tts_ready=s.tts.ready,
            llm_ready=await s.llm.healthy(), embeddings_ready=s.llm.embeddings_ok,
            asr_error=s.asr.error, tts_error=s.tts.error, assistant_name=s.assistant_name,
            wake_phrases=s.wake_phrases, active_wake_model=active.name if active else None)

    @strawberry.field
    def devices(self, info: Info) -> list[Device]:
        hub = services(info).hub
        return [Device.of(d.snapshot()) for d in hub.all()] if hub else []

    @strawberry.field
    def events(self, info: Info, limit: int = 200, topics: Optional[list[str]] = None) -> list[Event]:
        return [Event.of(e) for e in services(info).bus.recent(limit, topics)]

    @strawberry.field
    def documents(self, info: Info) -> list[Document]:
        return [document_of(d) for d in services(info).knowledge.store.list()]

    @strawberry.field
    def document_content(self, info: Info, id: int) -> str:
        return services(info).knowledge.store.content(id)

    @strawberry.field
    def document_chunks(self, info: Info, id: int) -> list[Chunk]:
        rows = services(info).knowledge.store.chunks(id, only_enabled=False)
        return [Chunk(ord=r.ord, text=r.text) for r in rows]

    @strawberry.field
    def wake_models(self, info: Info) -> list[WakeModel]:
        s = services(info)
        active = s.wake_models.resolve(s.settings.current.wake.active_model)
        return [wake_model_of(m, active.id if active else None) for m in s.wake_models.list()]

    @strawberry.field
    def samples(self, info: Info, kind: Optional[str] = None) -> list[Sample]:
        store = services(info).samples
        return [Sample.of(x) for x in store.list(kind)] if store else []

    @strawberry.field
    def training(self, info: Info) -> TrainingOverview:
        s = services(info)
        counts = s.samples.counts() if s.samples else {}
        from ..training.synth import english_voices

        return TrainingOverview(
            phrases=s.wake_phrases,
            counts=[SampleCount(kind=k, total=v["total"], accepted=v["accepted"],
                                target=SAMPLE_TARGETS.get(k, 0)) for k, v in counts.items()],
            synthetic_voices=len(english_voices(s.tts)),
            busy=bool(s.trainer and s.trainer.busy))

    @strawberry.field
    def training_jobs(self, info: Info) -> list[TrainingJob]:
        trainer = services(info).trainer
        jobs = sorted(trainer.jobs.values(), key=lambda j: -j.started_at) if trainer else []
        return [TrainingJob.of(j) for j in jobs]

    @strawberry.field
    def settings(self, info: Info) -> SettingsPayload:
        return SettingsPayload(values=services(info).settings.current.to_dict(), schema=describe())

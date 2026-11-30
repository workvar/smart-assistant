"""GraphQL object types and converters from domain objects."""
from __future__ import annotations

from typing import Optional

import strawberry
from strawberry.scalars import JSON

from ..events import Event as DomainEvent


@strawberry.type
class SystemStatus:
    version: str
    asr_ready: bool
    tts_ready: bool
    llm_ready: bool
    embeddings_ready: Optional[bool]
    asr_error: Optional[str]
    tts_error: Optional[str]
    assistant_name: str
    wake_phrases: list[str]
    active_wake_model: Optional[str]


@strawberry.type
class Device:
    id: str
    state: str
    turn_id: str
    connected_at: float
    last_seen: float
    rtt_ms: Optional[float]
    level_db: float
    noise_floor_db: float
    dropped_frames: int
    wake_model: Optional[str]
    wake_scores: JSON
    stats: JSON
    history_turns: int

    @staticmethod
    def of(snap: dict) -> "Device":
        return Device(**snap)


@strawberry.type
class Event:
    id: int
    ts: float
    topic: str
    kind: str
    device_id: str
    turn_id: str
    data: JSON

    @staticmethod
    def of(e: DomainEvent) -> "Event":
        return Event(id=e.id, ts=e.ts, topic=e.topic, kind=e.kind, device_id=e.device_id,
                     turn_id=e.turn_id, data=e.data)


@strawberry.type
class Chunk:
    ord: int
    text: str


@strawberry.type
class Document:
    id: int
    title: str
    kind: str
    filename: str
    status: str
    error: str
    enabled: bool
    pinned: bool
    chunk_count: int
    embedded: bool
    chars: int
    created_at: float
    updated_at: float


@strawberry.type
class UploadResult:
    filename: str
    document_id: Optional[int]
    error: Optional[str]


@strawberry.type
class KnowledgeHit:
    title: str
    text: str
    score: float


@strawberry.type
class AskResult:
    question: str
    answer: str
    latency_ms: int
    pinned: int
    hits: list[KnowledgeHit]


@strawberry.type
class WakeModel:
    id: str
    name: str
    source: str
    phrases: list[str]
    created_at: float
    metrics: JSON
    available: bool
    active: bool


@strawberry.type
class Sample:
    id: str
    kind: str
    source: str
    accepted: bool
    duration_s: float
    created_at: float
    reasons: list[str]
    warnings: list[str]
    metrics: JSON
    transcript: str
    label: str

    @strawberry.field
    def url(self) -> str:
        return f"/media/samples/{self.id}.wav"

    @staticmethod
    def of(s) -> "Sample":
        return Sample(id=s.id, kind=s.kind, source=s.source, accepted=s.accepted,
                      duration_s=s.duration_s, created_at=s.created_at, reasons=s.reasons,
                      warnings=s.warnings, metrics=s.metrics, transcript=s.transcript, label=s.label)


@strawberry.type
class SampleCount:
    kind: str
    total: int
    accepted: int
    target: int


@strawberry.type
class TrainingOverview:
    phrases: list[str]
    counts: list[SampleCount]
    synthetic_voices: int
    busy: bool


@strawberry.type
class TrainingJob:
    id: str
    name: str
    phrases: list[str]
    status: str
    stage: str
    progress: float
    message: str
    started_at: float
    finished_at: Optional[float]
    model_id: Optional[str]
    metrics: JSON
    warnings: list[str]
    error: str

    @staticmethod
    def of(job) -> "TrainingJob":
        from dataclasses import asdict

        return TrainingJob(**asdict(job))


@strawberry.type
class SettingsPayload:
    values: JSON
    schema: JSON

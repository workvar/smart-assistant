"""Domain object to GraphQL type converters."""
from __future__ import annotations

from typing import Optional

from ..knowledge.store import Document as DomainDocument
from ..wake.registry import WakeModelInfo
from .types import Document, WakeModel


def document_of(d: DomainDocument) -> Document:
    return Document(id=d.id, title=d.title, kind=d.kind, filename=d.filename, status=d.status,
                    error=d.error, enabled=d.enabled, pinned=d.pinned, chunk_count=d.chunk_count,
                    embedded=d.embedded, chars=d.chars, created_at=d.created_at, updated_at=d.updated_at)


def wake_model_of(m: WakeModelInfo, active_id: Optional[str]) -> WakeModel:
    return WakeModel(id=m.id, name=m.name, source=m.source, phrases=m.phrases,
                     created_at=m.created_at, metrics=m.metrics, available=m.available,
                     active=m.id == active_id)

"""Mutations for the knowledge base."""
from __future__ import annotations

from typing import Optional

import strawberry
from strawberry.file_uploads import Upload
from strawberry.types import Info

from ..dialog.llm import LlmError
from ..dialog.text_ask import ask_text
from ..knowledge.extract import ExtractError
from .context import services
from .convert import document_of
from .types import AskResult, Document, KnowledgeHit, UploadResult


@strawberry.type
class KnowledgeMutations:
    @strawberry.mutation
    async def upload_documents(self, info: Info, files: list[Upload]) -> list[UploadResult]:
        knowledge = services(info).knowledge
        results = []
        for f in files:
            name = getattr(f, "filename", None) or "upload.txt"
            try:
                data = await f.read()
                doc_id = knowledge.add_file(name, data)
                results.append(UploadResult(filename=name, document_id=doc_id, error=None))
            except ExtractError as exc:
                results.append(UploadResult(filename=name, document_id=None, error=str(exc)))
        return results

    @strawberry.mutation
    def create_note(self, info: Info, title: str, text: str, pinned: bool = False) -> Document:
        knowledge = services(info).knowledge
        doc_id = knowledge.add_note(title, text, pinned)
        return document_of(knowledge.store.get(doc_id))  # type: ignore[arg-type]

    @strawberry.mutation
    def update_document(self, info: Info, id: int, title: Optional[str] = None,
                        enabled: Optional[bool] = None, pinned: Optional[bool] = None,
                        content: Optional[str] = None) -> Document:
        knowledge = services(info).knowledge
        if knowledge.store.get(id) is None:
            raise ValueError(f"document {id} not found")
        knowledge.update(id, title=title, enabled=enabled, pinned=pinned, content=content)
        return document_of(knowledge.store.get(id))  # type: ignore[arg-type]

    @strawberry.mutation
    def delete_document(self, info: Info, id: int) -> bool:
        return services(info).knowledge.delete(id)

    @strawberry.mutation
    def reindex_knowledge(self, info: Info) -> int:
        return services(info).knowledge.reindex_all()

    @strawberry.mutation
    async def ask_text(self, info: Info, question: str) -> AskResult:
        if not question.strip():
            raise ValueError("question is empty")
        try:
            r = await ask_text(services(info), question.strip())
        except LlmError as exc:
            raise ValueError(str(exc)) from exc
        return AskResult(question=r.question, answer=r.answer, latency_ms=r.latency_ms, pinned=r.pinned,
                         hits=[KnowledgeHit(title=h.title, text=h.text, score=round(h.score, 3))
                               for h in r.hits])

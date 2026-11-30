"""Knowledge facade: ingest documents and fetch context for a question."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..dialog.llm import OllamaClient
from ..events import EventBus
from .chunker import chunk_text
from .extract import extract_text
from .retriever import Hit, Retriever
from .store import DocumentStore

log = logging.getLogger("smart_assistant.knowledge")
EMBED_BATCH = 16


@dataclass(frozen=True)
class Context:
    text: str
    hits: list[Hit]
    pinned: list[str]


class KnowledgeService:
    def __init__(self, store: DocumentStore, llm: OllamaClient, bus: EventBus):
        self.store = store
        self.llm = llm
        self.bus = bus
        self.retriever = Retriever(store)
        self._tasks: set[asyncio.Task] = set()

    # ---- ingest ---------------------------------------------------------
    def add_file(self, filename: str, data: bytes) -> int:
        """Extract synchronously (fast, gives immediate errors), embed in background."""
        text = extract_text(filename, data)
        kind = "pdf" if filename.lower().endswith(".pdf") else "text"
        doc_id = self.store.create(Path(filename).stem, kind, text, filename=filename)
        self._schedule(doc_id)
        return doc_id

    def add_note(self, title: str, text: str, pinned: bool = False) -> int:
        if not text.strip():
            raise ValueError("note text is empty")
        doc_id = self.store.create(title.strip() or "Note", "note", text.strip(), pinned=pinned)
        self._schedule(doc_id)
        return doc_id

    def update(self, doc_id: int, title: Optional[str] = None, enabled: Optional[bool] = None,
               pinned: Optional[bool] = None, content: Optional[str] = None) -> None:
        self.store.update(doc_id, title=title, enabled=enabled, pinned=pinned, content=content)
        if content is not None:
            self.store.update(doc_id, status="processing")
            self._schedule(doc_id)
        self.retriever.invalidate()
        self.bus.publish("knowledge", "updated", {"id": doc_id})

    def delete(self, doc_id: int) -> bool:
        ok = self.store.delete(doc_id)
        self.retriever.invalidate()
        self.bus.publish("knowledge", "deleted", {"id": doc_id})
        return ok

    def reindex_all(self) -> int:
        self.llm.embeddings_ok = None  # retry the embed model
        docs = self.store.list()
        for doc in docs:
            self._schedule(doc.id)
        return len(docs)

    def _schedule(self, doc_id: int) -> None:
        task = asyncio.get_running_loop().create_task(self._ingest(doc_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def wait_idle(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def _ingest(self, doc_id: int) -> None:
        doc = self.store.get(doc_id)
        if doc is None:
            return
        self.bus.publish("knowledge", "processing", {"id": doc_id, "title": doc.title})
        try:
            chunks = chunk_text(self.store.content(doc_id))
            vectors: list = []
            for i in range(0, len(chunks), EMBED_BATCH):
                batch = await self.llm.embed([f"{doc.title}\n{c}" for c in chunks[i:i + EMBED_BATCH]])
                if batch is None:
                    vectors = []
                    break
                vectors.extend(batch)
            self.store.replace_chunks(doc_id, chunks, vectors or None)
            self.retriever.invalidate()
            self.bus.publish("knowledge", "ready", {"id": doc_id, "title": doc.title,
                                                    "chunks": len(chunks), "embedded": bool(vectors)})
        except Exception as exc:  # noqa: BLE001
            log.exception("ingest of document %s failed", doc_id)
            self.store.update(doc_id, status="failed", error=str(exc)[:300])
            self.bus.publish("knowledge", "failed", {"id": doc_id, "error": str(exc)})

    # ---- retrieval ------------------------------------------------------
    async def context_for(self, question: str, k: int) -> Context:
        vectors = await self.llm.embed([question]) if self.llm.embeddings_ok is not False else None
        pinned = self.store.pinned()
        pinned_ids = {doc_id for doc_id, _ in pinned}
        hits = [h for h in self.retriever.search(question, vectors[0] if vectors else None, k=k + 2)
                if h.doc_id not in pinned_ids][:k]
        texts = [text for _, text in pinned]
        return Context("\n\n".join(texts + [h.text for h in hits]), hits, texts)

    def seed_from_profile(self, path: Path) -> None:
        """Import the profile's knowledge file once, on an empty database."""
        if self.store.count() > 0 or not path.exists():
            return
        text = path.read_text("utf-8").strip()
        if text:
            doc_id = self.store.create(f"{path.stem} (profile)", "profile", text, filename=path.name)
            self._schedule(doc_id)
            log.info("seeded knowledge from %s", path)

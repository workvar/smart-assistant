"""CRUD for documents and their chunks."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

from .db import Database


@dataclass(frozen=True)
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


@dataclass(frozen=True)
class ChunkRow:
    id: int
    doc_id: int
    title: str
    ord: int
    text: str
    embedding: Optional[np.ndarray]


_DOC_COLS = ("id, title, kind, filename, status, error, enabled, pinned, chunk_count, "
             "embedded, length(content) AS chars, created_at, updated_at")


def _doc(row) -> Document:
    return Document(row["id"], row["title"], row["kind"], row["filename"], row["status"],
                    row["error"], bool(row["enabled"]), bool(row["pinned"]),
                    row["chunk_count"], bool(row["embedded"]), row["chars"],
                    row["created_at"], row["updated_at"])


class DocumentStore:
    def __init__(self, db: Database):
        self.db = db

    def create(self, title: str, kind: str, content: str, filename: str = "",
               pinned: bool = False) -> int:
        now = time.time()
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO documents (title, kind, filename, content, pinned, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)", (title, kind, filename, content, int(pinned), now, now))
            return int(cur.lastrowid)

    def list(self) -> list[Document]:
        with self.db.tx() as c:
            rows = c.execute(f"SELECT {_DOC_COLS} FROM documents ORDER BY pinned DESC, updated_at DESC")
            return [_doc(r) for r in rows.fetchall()]

    def get(self, doc_id: int) -> Optional[Document]:
        with self.db.tx() as c:
            row = c.execute(f"SELECT {_DOC_COLS} FROM documents WHERE id = ?", (doc_id,)).fetchone()
            return _doc(row) if row else None

    def content(self, doc_id: int) -> str:
        with self.db.tx() as c:
            row = c.execute("SELECT content FROM documents WHERE id = ?", (doc_id,)).fetchone()
            return row["content"] if row else ""

    def count(self) -> int:
        with self.db.tx() as c:
            return int(c.execute("SELECT COUNT(*) FROM documents").fetchone()[0])

    def update(self, doc_id: int, **fields) -> None:
        allowed = {"title", "enabled", "pinned", "content", "status", "error"}
        sets = {k: (int(v) if isinstance(v, bool) else v) for k, v in fields.items()
                if k in allowed and v is not None}
        if not sets:
            return
        sets["updated_at"] = time.time()
        sql = ", ".join(f"{k} = ?" for k in sets)
        with self.db.tx() as c:
            c.execute(f"UPDATE documents SET {sql} WHERE id = ?", (*sets.values(), doc_id))

    def delete(self, doc_id: int) -> bool:
        with self.db.tx() as c:
            return c.execute("DELETE FROM documents WHERE id = ?", (doc_id,)).rowcount > 0

    def replace_chunks(self, doc_id: int, texts: Sequence[str],
                       embeddings: Optional[Sequence[np.ndarray]]) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            for i, text in enumerate(texts):
                blob = embeddings[i].astype(np.float32).tobytes() if embeddings else None
                c.execute("INSERT INTO chunks (doc_id, ord, text, embedding) VALUES (?, ?, ?, ?)",
                          (doc_id, i, text, blob))
            c.execute("UPDATE documents SET chunk_count = ?, embedded = ?, status = 'ready', "
                      "error = '', updated_at = ? WHERE id = ?",
                      (len(texts), int(bool(embeddings)), time.time(), doc_id))

    def chunks(self, doc_id: Optional[int] = None, only_enabled: bool = True) -> list[ChunkRow]:
        sql = ("SELECT c.id, c.doc_id, d.title, c.ord, c.text, c.embedding FROM chunks c "
               "JOIN documents d ON d.id = c.doc_id WHERE 1=1")
        args: list = []
        if doc_id is not None:
            sql += " AND c.doc_id = ?"
            args.append(doc_id)
        if only_enabled:
            sql += " AND d.enabled = 1 AND d.status = 'ready'"
        sql += " ORDER BY c.doc_id, c.ord"
        with self.db.tx() as c:
            rows = c.execute(sql, args).fetchall()
        return [ChunkRow(r["id"], r["doc_id"], r["title"], r["ord"], r["text"],
                         np.frombuffer(r["embedding"], dtype=np.float32) if r["embedding"] else None)
                for r in rows]

    def pinned(self) -> list[tuple[int, str]]:
        """(id, content) of enabled pinned documents, oldest first."""
        with self.db.tx() as c:
            rows = c.execute("SELECT id, content FROM documents WHERE pinned = 1 AND enabled = 1 "
                             "AND status = 'ready' ORDER BY updated_at").fetchall()
        return [(r["id"], r["content"].strip()) for r in rows if r["content"].strip()]

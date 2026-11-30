"""Hybrid retrieval: embedding similarity plus keyword (TF-IDF) overlap.

Keyword scoring means retrieval still works with no embedding model, and it
rescues exact names and numbers ("B Tech", "room 204") that embeddings blur.
The matrix is rebuilt lazily after any document change.
"""
from __future__ import annotations

import math
import re
import threading
from collections import Counter
from dataclasses import dataclass
from typing import Optional

import numpy as np

from .store import ChunkRow, DocumentStore

_TOKEN = re.compile(r"[a-z0-9ऀ-ॿ]+")
_STOP = set("a an the is are was to of in on for at by with and or what where when how who "
            "which do does can tell me about i you your my it this that please".split())


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


@dataclass(frozen=True)
class Hit:
    doc_id: int
    title: str
    text: str
    score: float


class _Index:
    def __init__(self, rows: list[ChunkRow]):
        self.rows = rows
        dims = {r.embedding.shape[0] for r in rows if r.embedding is not None}
        self.matrix: Optional[np.ndarray] = None
        if rows and len(dims) == 1 and all(r.embedding is not None for r in rows):
            m = np.stack([r.embedding for r in rows])  # type: ignore[misc]
            self.matrix = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-9)
        self.tf = [Counter(tokens(r.title + " " + r.text)) for r in rows]
        df = Counter(t for tf in self.tf for t in tf)
        n = max(1, len(rows))
        self.idf = {t: math.log(1 + n / c) for t, c in df.items()}


class Retriever:
    def __init__(self, store: DocumentStore, embed_weight: float = 0.7):
        self.store = store
        self.embed_weight = embed_weight
        self._index: Optional[_Index] = None
        self._lock = threading.Lock()

    def invalidate(self) -> None:
        with self._lock:
            self._index = None

    def _get(self) -> _Index:
        with self._lock:
            if self._index is None:
                self._index = _Index(self.store.chunks())
            return self._index

    def search(self, query: str, query_vec: Optional[np.ndarray], k: int = 3,
               min_score: float = 0.12) -> list[Hit]:
        index = self._get()
        if not index.rows:
            return []
        lexical = self._lexical(index, query)
        if index.matrix is not None and query_vec is not None and query_vec.shape[0] == index.matrix.shape[1]:
            q = query_vec / (np.linalg.norm(query_vec) + 1e-9)
            dense = np.clip(index.matrix @ q, 0, 1)
            scores = self.embed_weight * dense + (1 - self.embed_weight) * lexical
        else:
            scores = lexical
        order = np.argsort(-scores)[:k]
        return [Hit(index.rows[i].doc_id, index.rows[i].title, index.rows[i].text, float(scores[i]))
                for i in order if scores[i] >= min_score]

    @staticmethod
    def _lexical(index: _Index, query: str) -> np.ndarray:
        q = tokens(query)
        out = np.zeros(len(index.rows), dtype=np.float32)
        if not q:
            return out
        q_weight = sum(index.idf.get(t, 0.0) for t in set(q)) or 1.0
        for i, tf in enumerate(index.tf):
            hit = sum(index.idf.get(t, 0.0) for t in set(q) if tf.get(t))
            out[i] = hit / q_weight
        return out

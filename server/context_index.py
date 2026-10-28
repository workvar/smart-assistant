"""
Lightweight in-memory vector index for the college context.

Why this exists: stuffing the full college info file (~1-3 KB → ~500-1000
tokens) into every system prompt costs real seconds of LLM prompt-eval
on CPU. With RAG we embed the file once at startup, then at query time
embed the user's question and pass only the top-K most relevant chunks
to the LLM. Prompt-eval cost drops in proportion to the context size.

Backed by Ollama's `/api/embeddings` endpoint so we don't pull in
sentence-transformers / torch. Default model: `nomic-embed-text`
(274 MB, run `ollama pull nomic-embed-text` once on the server).
Falls back to returning the full context if embeddings aren't
available — so the server still works without the embed model.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

import httpx
import numpy as np

log = logging.getLogger("maya-server")


def _chunk(text: str, target_chars: int = 600) -> list[str]:
    """Split `text` into paragraph-sized chunks of ~target_chars each.

    Paragraphs (separated by blank lines) are kept whole when possible;
    consecutive small paragraphs are merged so chunks land near the
    target size without exceeding it by much. Very long paragraphs are
    split on sentence boundaries.
    """
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    cur = ""
    for p in paragraphs:
        # Split a giant paragraph by sentence first.
        if len(p) > target_chars * 1.5:
            sentences = re.split(r"(?<=[.!?])\s+", p)
            for s in sentences:
                if len(cur) + len(s) > target_chars and cur:
                    chunks.append(cur.strip())
                    cur = ""
                cur = (cur + " " + s).strip()
            continue
        if len(cur) + len(p) > target_chars and cur:
            chunks.append(cur.strip())
            cur = p
        else:
            cur = (cur + "\n\n" + p).strip() if cur else p
    if cur:
        chunks.append(cur.strip())
    return chunks


class ContextIndex:
    """Embed once, search forever (per server lifetime)."""

    def __init__(self, ollama_base_url: str, embed_model: str = "nomic-embed-text"):
        # ollama_base_url looks like http://host:port — derive the embed endpoint.
        self.embed_url = ollama_base_url.rstrip("/") + "/api/embeddings"
        self.embed_model = embed_model
        self.chunks: list[str] = []
        self.embeddings: Optional[np.ndarray] = None
        self.ready: bool = False

    async def build(self, context: str, client: httpx.AsyncClient) -> None:
        """Chunk + embed `context`. Idempotent — safe to call on reload."""
        self.chunks = _chunk(context)
        if not self.chunks:
            log.warning("[rag] context is empty — index not built.")
            return
        embs = []
        for c in self.chunks:
            emb = await self._embed(c, client)
            if emb is None:
                log.warning("[rag] embed model unavailable — RAG disabled.")
                self.ready = False
                self.embeddings = None
                return
            embs.append(emb)
        self.embeddings = np.vstack(embs).astype(np.float32)
        self.ready = True
        log.info(f"[rag] indexed {len(self.chunks)} chunks (dim={self.embeddings.shape[1]}).")

    async def retrieve(
        self, query: str, client: httpx.AsyncClient, top_k: int = 3
    ) -> list[str]:
        """Return the top-K most relevant chunks for `query`. Empty on failure."""
        if not self.ready or self.embeddings is None:
            return []
        q = await self._embed(query, client)
        if q is None:
            return []
        # Cosine similarity = normalised dot product.
        a = self.embeddings
        denom = np.linalg.norm(a, axis=1) * np.linalg.norm(q)
        sims = (a @ q) / np.maximum(denom, 1e-9)
        top_idx = np.argsort(-sims)[: max(1, top_k)]
        return [self.chunks[i] for i in top_idx]

    async def _embed(
        self, text: str, client: httpx.AsyncClient
    ) -> Optional[np.ndarray]:
        try:
            r = await client.post(
                self.embed_url,
                json={"model": self.embed_model, "prompt": text},
                timeout=30.0,
            )
            r.raise_for_status()
            return np.array(r.json()["embedding"], dtype=np.float32)
        except Exception as e:
            log.debug("[rag] embed call failed: %s", e)
            return None

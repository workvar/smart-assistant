"""Async Ollama client: streaming chat and embeddings over one pooled connection."""
from __future__ import annotations

import json
import logging
from typing import AsyncIterator, Optional

import httpx
import numpy as np

from ..config import OllamaConfig

log = logging.getLogger("smart_assistant.llm")


class LlmError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, cfg: OllamaConfig):
        self.cfg = cfg
        self._http: Optional[httpx.AsyncClient] = None
        self.embeddings_ok: Optional[bool] = None

    async def start(self) -> None:
        self._http = httpx.AsyncClient(base_url=self.cfg.base_url, timeout=httpx.Timeout(90, connect=5))

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()

    @property
    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            raise LlmError("LLM client not started")
        return self._http

    async def healthy(self) -> bool:
        try:
            resp = await self.http.get("/api/tags", timeout=3)
            return resp.status_code == 200
        except Exception:  # noqa: BLE001
            return False

    async def stream_chat(self, messages: list[dict], options: dict) -> AsyncIterator[str]:
        payload = {"model": self.cfg.chat_model, "messages": messages, "stream": True,
                   "options": options, "keep_alive": self.cfg.keep_alive}
        try:
            async with self.http.stream("POST", "/api/chat", json=payload) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode(errors="ignore")[:200]
                    raise LlmError(f"Ollama error {resp.status_code}: {body}")
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    token = (data.get("message") or {}).get("content", "")
                    if token:
                        yield token
                    if data.get("done"):
                        break
        except httpx.ConnectError as exc:
            raise LlmError(f"cannot reach Ollama at {self.cfg.base_url}") from exc
        except httpx.TimeoutException as exc:
            raise LlmError("Ollama timed out") from exc

    async def chat(self, messages: list[dict], options: dict) -> str:
        return "".join([t async for t in self.stream_chat(messages, options)]).strip()

    async def embed(self, texts: list[str]) -> Optional[list[np.ndarray]]:
        """Embed texts; returns None if no embedding model is available."""
        if not texts or self.embeddings_ok is False:
            return None
        try:
            resp = await self.http.post("/api/embed", json={"model": self.cfg.embed_model,
                                                             "input": texts}, timeout=120)
            if resp.status_code == 200:
                vectors = resp.json().get("embeddings") or []
                self.embeddings_ok = len(vectors) == len(texts)
                return [np.asarray(v, dtype=np.float32) for v in vectors] if self.embeddings_ok else None
            if resp.status_code == 404 and "model" in resp.text:
                log.warning("embedding model %s missing: ollama pull %s",
                            self.cfg.embed_model, self.cfg.embed_model)
                self.embeddings_ok = False
            return None
        except Exception as exc:  # noqa: BLE001
            log.warning("embedding request failed: %s", exc)
            return None

    async def warm_up(self) -> None:
        try:
            await self.chat([{"role": "user", "content": "hi"}], {"num_predict": 1})
            log.info("Ollama model %s warm", self.cfg.chat_model)
        except Exception as exc:  # noqa: BLE001
            log.warning("Ollama warm-up failed: %s", exc)

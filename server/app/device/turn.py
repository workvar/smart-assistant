"""One answer: knowledge -> LLM -> sentences -> TTS -> paced audio to the Pi.

Synthesis runs one or two sentences ahead of playback in a producer task so
there are no gaps between sentences. Cancelling the runner (an interruption)
stops audio immediately; `heard_text()` then says what the visitor heard.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from ..dialog.llm import LlmError
from ..dialog.prompts import InterruptNote, build_messages, llm_options, system_message
from ..speech.sentences import SentenceSplitter

if TYPE_CHECKING:
    from ..services import Services
    from .session import DeviceSession

log = logging.getLogger("smart_assistant.turn")
_DONE = object()


@dataclass
class TurnResult:
    question: str
    answer: str = ""
    completed: bool = False
    schedule: list[tuple[float, str]] = field(default_factory=list)  # (audible_at, sentence)

    def heard_text(self) -> str:
        now = time.monotonic()
        return " ".join(text for at, text in self.schedule if at <= now).strip()


class TurnRunner:
    def __init__(self, services: "Services", session: "DeviceSession"):
        self.s = services
        self.session = session

    async def answer(self, turn_id: str, question: str, note: Optional[InterruptNote],
                     result: TurnResult) -> TurnResult:
        settings = self.s.settings.current
        emit = lambda kind, **d: self.session.emit_turn(turn_id, kind, **d)  # noqa: E731

        ctx = await self.s.knowledge.context_for(question, settings.reply.top_k_chunks)
        emit("knowledge", hits=[{"title": h.title, "score": round(h.score, 3)} for h in ctx.hits],
             pinned=len(ctx.pinned))
        block = self.s.context_block(ctx.text) if ctx.text else None
        messages = build_messages(system_message(self.s.system_rules, settings.reply),
                                  self.session.memory.messages(), question, block, note)

        async def tokens():
            first = True
            async for token in self.s.llm.stream_chat(messages, llm_options(settings.reply)):
                if first:
                    emit("llm_first_token")
                    first = False
                result.answer += token
                yield token

        try:
            await self.speak_stream(turn_id, tokens(), result)
        except LlmError as exc:
            emit("llm_error", error=str(exc))
            log.error("LLM failed: %s", exc)
            if not result.schedule:
                await self.speak_text(turn_id, self.s.phrase("llm_down"), result)
        return result

    async def speak_text(self, turn_id: str, text: str, result: TurnResult) -> TurnResult:
        async def one():
            yield text
        result.answer = result.answer or text
        await self.speak_stream(turn_id, one(), result)
        return result

    async def speak_stream(self, turn_id: str, tokens, result: TurnResult) -> None:
        queue: asyncio.Queue = asyncio.Queue(maxsize=3)
        producer = asyncio.create_task(self._produce(tokens, queue))
        stream = None
        try:
            while True:
                item = await queue.get()
                if item is _DONE:
                    break
                if isinstance(item, BaseException):
                    raise item
                sentence, pcm = item
                if not pcm:
                    continue
                if stream is None:
                    stream = self.session.playback.open(self.s.tts.sample_rate)
                    await self.session.on_speaking(turn_id)
                    self.session.emit_turn(turn_id, "tts_first_audio")
                audible_at = time.monotonic() + max(0.0, stream.sent_s - stream.played_s())
                result.schedule.append((audible_at, sentence))
                self.session.echo.record(sentence, len(pcm) / 2 / self.s.tts.sample_rate)
                for i in range(0, len(pcm), 3528):  # 80 ms chunks
                    await self.session.playback.write(stream, pcm[i:i + 3528])
            if stream is not None:
                self.session.playback.finish(stream)
                await self.session.playback.wait_drained(stream)
            result.completed = True
        finally:
            producer.cancel()

    async def _produce(self, tokens, queue: asyncio.Queue) -> None:
        splitter = SentenceSplitter()
        try:
            async for token in tokens:
                for sentence in splitter.feed(token):
                    await queue.put((sentence, await self.s.tts.render(sentence, cache=False)))
            tail = splitter.flush()
            if tail:
                await queue.put((tail, await self.s.tts.render(tail, cache=False)))
            await queue.put(_DONE)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001
            await queue.put(exc)

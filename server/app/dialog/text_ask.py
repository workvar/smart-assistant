"""Answer a typed question with the same knowledge and prompt as a voice turn.

Used by the admin UI's "test a question" box, so knowledge edits can be
checked without speaking to the device.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..knowledge.retriever import Hit
from .prompts import build_messages, llm_options, system_message

if TYPE_CHECKING:
    from ..services import Services


@dataclass(frozen=True)
class TextAnswer:
    question: str
    answer: str
    latency_ms: int
    hits: list[Hit]
    pinned: int


async def ask_text(services: "Services", question: str) -> TextAnswer:
    started = time.monotonic()
    reply = services.settings.current.reply
    quick = services.quick_reply(question)
    if quick:
        return TextAnswer(question, quick, int((time.monotonic() - started) * 1000), [], 0)
    ctx = await services.knowledge.context_for(question, reply.top_k_chunks)
    block = services.context_block(ctx.text) if ctx.text else None
    messages = build_messages(system_message(services.system_rules, reply), [], question, block)
    answer = await services.llm.chat(messages, llm_options(reply))
    return TextAnswer(question, answer, int((time.monotonic() - started) * 1000), ctx.hits, len(ctx.pinned))

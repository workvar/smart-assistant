"""Build the LLM message list for one turn.

Prefix-cache friendly: the system message only changes when the profile or the
reply settings change, history is append-only, and everything that varies per
question (retrieved knowledge, interruption notes) rides in the final user
message.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..settings import ReplySettings


@dataclass(frozen=True)
class InterruptNote:
    kind: str  # related | new_topic | correction | continuation
    previous_question: str
    partial_answer: str = ""


def system_message(rules: str, reply: ReplySettings) -> str:
    extra = [f"LENGTH: at most {reply.max_words} words and two sentences. This overrides any other length rule."]
    if reply.tone.strip():
        extra.append(f"TONE: {reply.tone.strip()}")
    return rules.rstrip() + "\n\n" + "\n".join(extra)


def _interrupt_text(note: InterruptNote) -> str:
    q, said = note.previous_question, note.partial_answer.strip()
    if note.kind == "related":
        heard = f' You had said: "{said}".' if said else ""
        return (f'(The visitor interrupted your answer to "{q}".{heard} '
                "They are following up on it, so answer in that light.)")
    if note.kind == "new_topic":
        return "(The visitor cut off your previous answer to ask something new. Answer only the new question.)"
    if note.kind == "correction":
        return f'(The visitor corrected their earlier request "{q}". Answer the corrected request.)'
    return ""


def build_messages(system: str, history: list[dict], question: str,
                   context_block: Optional[str], note: Optional[InterruptNote] = None) -> list[dict]:
    parts = []
    if context_block:
        parts.append(context_block)
    if note is not None:
        text = _interrupt_text(note)
        if text:
            parts.append(text)
    parts.append(f"Visitor asks: {question}")
    return [{"role": "system", "content": system}, *history,
            {"role": "user", "content": "\n\n".join(parts)}]


def llm_options(reply: ReplySettings) -> dict:
    return {"temperature": reply.temperature, "top_p": 0.9,
            "num_predict": reply.num_predict, "num_ctx": 4096}

"""Turn a finished utterance into a plan: answer, stop, repeat, or ignore."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from ..dialog.interrupts import command_of, cosine, merge_while_thinking, relation
from ..dialog.prompts import InterruptNote
from ..speech.text_corrector import correct
from ..wake.phrase_match import wake_prefix_words

if TYPE_CHECKING:
    from ..services import Services


@dataclass(frozen=True)
class Origin:
    """Why we were listening, and what (if anything) was interrupted."""
    mode: str  # wake | follow_up | barge_in | add_to
    previous_question: str = ""
    partial_answer: str = ""
    previous_audio: Optional[tuple[int, int]] = None  # sample range of an untranscribed request


@dataclass(frozen=True)
class Plan:
    action: str  # answer | quick | stop | repeat | unclear | ignore
    question: str = ""
    reply: str = ""
    note: Optional[InterruptNote] = None
    relation: str = ""


def strip_wake_phrase(text: str, phrases: list[str], confusables: dict) -> str:
    """Drop a leading "Hello Smart Assistant" (or its tail) captured with the request."""
    n = wake_prefix_words(text, phrases, confusables)
    return " ".join(text.split()[n:]).lstrip(" ,.!?") if n else text


async def plan_for(services: "Services", text: str, origin: Origin) -> Plan:
    text = strip_wake_phrase(correct(text.strip()), services.wake_phrases,
                             dict(services.profile.wake.confusables))  # type: ignore[attr-defined]
    if not text:
        # Nagging is only right when the user deliberately woke the assistant.
        return Plan("unclear" if origin.mode == "wake" else "ignore")

    command = command_of(text)
    if command == "stop":
        return Plan("stop", text, relation="stop")
    if command == "repeat":
        return Plan("repeat", text, relation="repeat")

    if origin.mode == "follow_up" and len(text.split()) < 2 and not services.quick_reply(text):
        # One stray word in the follow-up window is usually room chatter.
        return Plan("ignore", text)

    if origin.mode == "add_to" and origin.previous_question:
        merged, kind = merge_while_thinking(origin.previous_question, text)
        return Plan("answer", merged, relation=kind)

    note = None
    rel = ""
    if origin.mode == "barge_in" and origin.previous_question:
        similarity = await _similarity(services, origin.previous_question, text)
        rel = relation(origin.previous_question, text, similarity)
        note = InterruptNote(rel, origin.previous_question, origin.partial_answer)

    quick = services.quick_reply(text)
    if quick and note is None:
        return Plan("quick", text, reply=quick, relation="quick_reply")
    return Plan("answer", text, note=note, relation=rel)


async def _similarity(services: "Services", a: str, b: str) -> Optional[float]:
    try:
        vectors = await asyncio.wait_for(services.llm.embed([a, b]), timeout=2.0)
    except asyncio.TimeoutError:
        return None
    if not vectors or len(vectors) != 2:
        return None
    return cosine(vectors[0], vectors[1])

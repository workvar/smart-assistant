"""Typed view of a rendered profile."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Dict, List, Type, TypeVar

from .errors import ProfileError

T = TypeVar("T")

PHRASE_KEYS = (
    "startup", "goodbye", "unsupported_language", "unclear",
    "followup_timeout", "dj_greeting", "dj_unclear", "dj_unavailable",
    "checking", "tts_test",
)
QUICK_REPLY_KEYS = (
    "hello", "good_morning", "good_afternoon", "good_evening",
    "how_are_you", "who_are_you", "what_can_you_do", "thanks", "bye",
    "are_you_there",
)


@dataclass(frozen=True)
class Identity:
    assistant_name: str
    organization_name: str
    organization_type: str
    role: str
    topics: str
    alt_names: List[str]


@dataclass(frozen=True)
class Languages:
    spoken: List[str]


@dataclass(frozen=True)
class Knowledge:
    file: str
    label: str
    fallback_reply: str
    fallback_context: str


@dataclass(frozen=True)
class Prompt:
    system_rules: str
    abbreviations: str
    vague_example: str
    unsupported_reply: str
    examples: List[Dict[str, str]]


@dataclass(frozen=True)
class Matching:
    greeting_words: List[str]


@dataclass(frozen=True)
class Dj:
    enabled: bool
    name: str
    aliases: List[str]


@dataclass(frozen=True)
class Wake:
    phrases: List[str]
    model_file: str
    confusables: Dict[str, List[str]]


@dataclass(frozen=True)
class Asr:
    initial_prompt: str


@dataclass(frozen=True)
class Service:
    api_title: str
    api_description: str


@dataclass(frozen=True)
class Profile:
    name: str
    directory: Path
    knowledge_path: Path
    context_label: str
    identity: Identity
    languages: Languages
    knowledge: Knowledge
    prompt: Prompt
    matching: Matching
    dj: Dj
    wake: Wake
    asr: Asr
    service: Service
    phrases: Dict[str, Any]
    quick_replies: Dict[str, str]


def section(cls: Type[T], data: Dict[str, Any], where: str) -> T:
    """Build a dataclass from a dict, rejecting missing and unknown keys."""
    wanted = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    unknown = set(data) - wanted
    missing = wanted - set(data)
    if unknown:
        raise ProfileError(f"[{where}] unknown keys: {sorted(unknown)}")
    if missing:
        raise ProfileError(f"[{where}] missing keys: {sorted(missing)}")
    return cls(**data)


def require_keys(data: Dict[str, Any], keys: tuple, where: str) -> None:
    missing = [key for key in keys if key not in data]
    unknown = [key for key in data if key not in keys]
    if missing or unknown:
        raise ProfileError(
            f"[{where}] missing {missing or 'none'}, unknown {unknown or 'none'}"
        )

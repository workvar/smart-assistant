"""LLM prompt text derived from a profile."""

from __future__ import annotations

from .schema import Profile


def system_rules(profile: Profile) -> str:
    """Static behavioural rules. Must stay byte-identical on every turn so
    Ollama can reuse its cached prefix."""
    return profile.prompt.system_rules


def fallback_context(profile: Profile) -> str:
    """Used when the profile's knowledge file is missing or empty."""
    return profile.knowledge.fallback_context


def context_block(profile: Profile, context: str) -> str:
    """Wrap retrieved knowledge the way the rules refer to it."""
    return f"{profile.context_label}:\n---\n{context}\n---"


def system_prompt(profile: Profile, context: str) -> str:
    """Rules plus the full context in one string (RAG disabled path)."""
    return f"{system_rules(profile)}\n\n{context_block(profile, context)}"

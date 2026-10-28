"""Load, merge, render and validate a profile."""

from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Union

from .errors import ProfileError
from .paths import DEFAULTS_FILE, resolve_profile_path
from .render import join_words, render, slugify
from .schema import (
    PHRASE_KEYS, QUICK_REPLY_KEYS, Asr, Dj, Identity, Knowledge, Languages,
    Matching, Profile, Prompt, Service, Wake, require_keys, section,
)
from .tomlcompat import read_toml


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Tables merge key by key; every other value is replaced."""
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def build_context(merged: Dict[str, Any]) -> Dict[str, str]:
    """Values available as {placeholders} everywhere in the profile."""
    ident = merged["identity"]
    ctx = {k: v for k, v in ident.items() if isinstance(v, str)}
    spoken = merged["languages"]["spoken"]
    ctx["languages_or"] = join_words(spoken, "or")
    ctx["languages_and"] = join_words(spoken, "and")
    ctx["assistant_slug"] = slugify(ctx["assistant_name"])
    label = merged["knowledge"].get("label", "")
    ctx["context_label"] = label or f"{ctx['organization_type'].upper()} INFO"
    prompt = merged["prompt"]
    abbr, vague = prompt["abbreviations"], prompt["vague_example"]
    ctx["abbreviations_note"] = f" ({abbr})" if abbr else ""
    ctx["vague_note"] = f' (e.g. "{vague}")' if vague else ""
    ctx["fallback_reply"] = render(merged["knowledge"]["fallback_reply"], ctx)
    ctx["unsupported_reply"] = render(merged["prompt"]["unsupported_reply"], ctx)
    return ctx


def _examples_text(examples: list) -> str:
    return "\n".join(f'Q: "{e["q"]}" → "{e["a"]}"' for e in examples)


def _render_all(merged: Dict[str, Any]) -> Dict[str, Any]:
    ctx = build_context(merged)
    examples = render(merged["prompt"].pop("examples"), ctx)
    ctx["examples"] = _examples_text(examples)
    out = render(merged, ctx)
    out["prompt"]["examples"] = examples
    out["_context_label"] = ctx["context_label"]
    return out


def _build(name: str, path: Path, data: Dict[str, Any]) -> Profile:
    label = data.pop("_context_label")
    phrases, quick = data.pop("phrases"), data.pop("quick_replies")
    require_keys(phrases, PHRASE_KEYS, "phrases")
    require_keys(quick, QUICK_REPLY_KEYS, "quick_replies")
    directory = path.parent
    try:
        parts = dict(
            identity=section(Identity, data["identity"], "identity"),
            languages=section(Languages, data["languages"], "languages"),
            knowledge=section(Knowledge, data["knowledge"], "knowledge"),
            prompt=section(Prompt, data["prompt"], "prompt"),
            matching=section(Matching, data["matching"], "matching"),
            dj=section(Dj, data["dj"], "dj"),
            wake=section(Wake, data["wake"], "wake"),
            asr=section(Asr, data["asr"], "asr"),
            service=section(Service, data["service"], "service"),
        )
    except KeyError as exc:
        raise ProfileError(f"Missing table {exc}") from exc
    return Profile(
        name=name, directory=directory, context_label=label,
        knowledge_path=directory / parts["knowledge"].file,
        phrases=phrases, quick_replies=quick, **parts,
    )


def load_profile(source: Optional[Union[str, Path]] = None) -> Profile:
    """Load a profile by name, directory, or profile.toml path."""
    path = resolve_profile_path(source)
    merged = deep_merge(read_toml(DEFAULTS_FILE), read_toml(path))
    return _build(path.parent.name, path, _render_all(merged))


@lru_cache(maxsize=1)
def get_profile() -> Profile:
    """The active profile (selected by $PERSONA_PROFILE), loaded once."""
    return load_profile()


def reload_profile() -> Profile:
    get_profile.cache_clear()
    return get_profile()

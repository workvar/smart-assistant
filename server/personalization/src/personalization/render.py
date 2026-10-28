"""Placeholder rendering for profile text.

Placeholders use str.format syntax, for example {assistant_name}. Write
{{ and }} for literal braces. Unknown placeholders raise ProfileError so
typos surface at load time instead of at the first spoken sentence.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from .errors import ProfileError


class _StrictMap(dict):
    def __missing__(self, key: str) -> str:
        raise ProfileError(f"Unknown placeholder {{{key}}} in profile text")


def render(value: Any, ctx: Dict[str, str]) -> Any:
    """Render every string inside a str / list / dict tree."""
    if isinstance(value, str):
        try:
            return value.format_map(_StrictMap(ctx))
        except (ValueError, IndexError, KeyError) as exc:
            raise ProfileError(f"Bad template {value[:50]!r}: {exc}") from exc
    if isinstance(value, list):
        return [render(item, ctx) for item in value]
    if isinstance(value, dict):
        return {key: render(item, ctx) for key, item in value.items()}
    return value


def join_words(items: List[str], joiner: str) -> str:
    """['a', 'b', 'c'] with 'or' gives 'a, b, or c'."""
    if len(items) <= 1:
        return "".join(items)
    if len(items) == 2:
        return f"{items[0]} {joiner} {items[1]}"
    return f"{', '.join(items[:-1])}, {joiner} {items[-1]}"


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")

"""
Strip markdown-ish noise from LLM output before it goes to TTS.

Gemma (and most chat LLMs) occasionally produce bold/italic markup
(`**word**`, `*word*`), inline code (`` `word` ``), bullet asterisks,
and other glyphs that TTS engines pronounce literally ("asterisk
asterisk word..."). This module removes them while preserving the
plain prose underneath.

Kept deliberately small + regex-based so it can run per-flush chunk
in the streaming WebSocket path without measurable latency.
"""
from __future__ import annotations

import re

# Order matters: handle paired/structural markup before stripping bare
# leftover characters.

# [text](url) → text   (link target rarely sounds good aloud)
_RE_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")

# **bold** / *italic* / __bold__ / _italic_  → bare text
_RE_BOLD_AST = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_RE_BOLD_UND = re.compile(r"__(.+?)__", re.DOTALL)
_RE_ITAL_AST = re.compile(r"\*(.+?)\*", re.DOTALL)
_RE_ITAL_UND = re.compile(r"(?<!\w)_(.+?)_(?!\w)")  # avoid snake_case

# `code` and ```block```  → bare text
_RE_CODE_FENCE = re.compile(r"```.*?```", re.DOTALL)
_RE_CODE_INLINE = re.compile(r"`([^`]+)`")

# ~~strike~~  → bare text
_RE_STRIKE = re.compile(r"~~(.+?)~~", re.DOTALL)

# Leading list markers: "* item", "- item", "+ item", "1. item"
_RE_LIST_BULLET = re.compile(r"(?m)^[ \t]*[\*\-\+][ \t]+")
_RE_LIST_NUM = re.compile(r"(?m)^[ \t]*\d+\.[ \t]+")

# Heading hashes / blockquote markers at line start.
_RE_HEADING = re.compile(r"(?m)^[ \t]*#{1,6}[ \t]*")
_RE_BLOCKQ = re.compile(r"(?m)^[ \t]*>[ \t]?")

# Any stray asterisks / backticks / tildes that survived the structural
# passes (e.g. unmatched `**` at end of a streamed chunk).
_RE_STRAY = re.compile(r"[*`~]+")

# Collapse runs of whitespace introduced by removals.
_RE_WS = re.compile(r"[ \t]{2,}")


def clean_for_tts(text: str) -> str:
    """Return `text` with markdown noise removed, suitable for TTS."""
    if not text:
        return text

    text = _RE_CODE_FENCE.sub(lambda m: m.group(0).strip("`"), text)
    text = _RE_CODE_INLINE.sub(r"\1", text)
    text = _RE_MD_LINK.sub(r"\1", text)
    text = _RE_BOLD_AST.sub(r"\1", text)
    text = _RE_BOLD_UND.sub(r"\1", text)
    text = _RE_ITAL_AST.sub(r"\1", text)
    text = _RE_ITAL_UND.sub(r"\1", text)
    text = _RE_STRIKE.sub(r"\1", text)
    text = _RE_LIST_BULLET.sub("", text)
    text = _RE_LIST_NUM.sub("", text)
    text = _RE_HEADING.sub("", text)
    text = _RE_BLOCKQ.sub("", text)
    text = _RE_STRAY.sub("", text)
    text = _RE_WS.sub(" ", text)
    return text.strip()

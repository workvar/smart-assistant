"""Split documents into retrieval-sized chunks.

Paragraphs stay whole where possible, small ones are merged, very long ones
are split on sentence boundaries. A short heading-like line is carried into
the chunks that follow it, so "Fees" sections keep their topic word.
"""
from __future__ import annotations

import re

_SENTENCE = re.compile(r"(?<=[.!?।])\s+")


def _is_heading(paragraph: str) -> bool:
    line = paragraph.strip()
    return "\n" not in line and len(line) < 60 and not line.endswith((".", "?", "!"))


def chunk_text(text: str, target: int = 700, hard_max: int = 1100) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    heading = ""

    def emit() -> None:
        nonlocal current
        body = current.strip()
        if body:
            prefix = f"{heading}\n" if heading and not body.startswith(heading) else ""
            chunks.append(prefix + body)
        current = ""

    for para in paragraphs:
        if _is_heading(para):
            emit()
            heading = para.strip("# ").strip()
            continue
        pieces = [para] if len(para) <= hard_max else _split_long(para, target)
        for piece in pieces:
            if current and len(current) + len(piece) > target:
                emit()
            current = f"{current}\n{piece}" if current else piece
    emit()
    if not chunks and heading:
        chunks.append(heading)
    return chunks


def _split_long(paragraph: str, target: int) -> list[str]:
    out, cur = [], ""
    for sentence in _SENTENCE.split(paragraph):
        if cur and len(cur) + len(sentence) > target:
            out.append(cur.strip())
            cur = ""
        cur = f"{cur} {sentence}".strip()
    if cur:
        out.append(cur)
    return out

"""Turn a stream of LLM tokens into speakable sentences.

The first chunk is released as early as possible (a clause is enough) so the
user hears the assistant start talking quickly; later chunks wait for full sentences,
which sound more natural.
"""
from __future__ import annotations

import re

_END = re.compile(r"([.!?।]+|\n)(\s+|$)")
_ABBREV = re.compile(r"\b(?:dr|mr|mrs|ms|prof|st|no|vs|etc|e\.g|i\.e|b\.tech|m\.tech|approx)\.$", re.I)
_CLAUSE = re.compile(r"[,;:]\s")


class SentenceSplitter:
    def __init__(self, min_chars: int = 12, first_clause_chars: int = 48):
        self.min_chars = min_chars
        self.first_clause_chars = first_clause_chars
        self._buf = ""
        self._emitted = 0

    def feed(self, token: str) -> list[str]:
        self._buf += token
        out: list[str] = []
        while True:
            piece = self._next()
            if piece is None:
                break
            out.append(piece)
        return out

    def flush(self) -> str:
        rest, self._buf = self._buf.strip(), ""
        return rest

    def _next(self) -> str | None:
        search_from = 0
        while True:
            match = _END.search(self._buf, search_from)
            if match is None:
                return self._early_clause()
            candidate = self._buf[: match.end(1)]
            # Skip "3.5", "Dr." and similar false ends.
            is_decimal = match.group(1) == "." and re.match(r"\d", self._buf[match.end(1):match.end(1) + 1] or "")
            if len(candidate.strip()) < self.min_chars or _ABBREV.search(candidate) or is_decimal:
                if match.end() >= len(self._buf):
                    return None
                search_from = match.end()
                continue
            self._buf = self._buf[match.end():]
            self._emitted += 1
            return candidate.strip()

    def _early_clause(self) -> str | None:
        if self._emitted or len(self._buf) < self.first_clause_chars:
            return None
        match = None
        for m in _CLAUSE.finditer(self._buf):
            if m.start() >= self.min_chars:
                match = m
        if match is None:
            return None
        piece, self._buf = self._buf[: match.start() + 1], self._buf[match.end():]
        self._emitted += 1
        return piece.strip()

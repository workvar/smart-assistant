"""Per-device conversation memory that forgets between visitors."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Callable


@dataclass
class Exchange:
    question: str
    answer: str
    interrupted: bool = False


class ConversationMemory:
    def __init__(self, max_turns: int, reset_after_s: Callable[[], float]):
        self._turns: deque[Exchange] = deque(maxlen=max_turns)
        self._reset_after_s = reset_after_s
        self._last = time.monotonic()

    def touch(self) -> None:
        """Clear stale history (a new visitor), then mark activity."""
        if time.monotonic() - self._last > self._reset_after_s():
            self._turns.clear()
        self._last = time.monotonic()

    def add(self, question: str, answer: str, interrupted: bool = False) -> None:
        self._turns.append(Exchange(question, answer, interrupted))
        self._last = time.monotonic()

    def clear(self) -> None:
        self._turns.clear()

    @property
    def last(self) -> Exchange | None:
        return self._turns[-1] if self._turns else None

    def messages(self) -> list[dict]:
        out: list[dict] = []
        for ex in self._turns:
            answer = ex.answer + (" [the visitor interrupted here]" if ex.interrupted else "")
            out.append({"role": "user", "content": ex.question})
            out.append({"role": "assistant", "content": answer.strip() or "..."})
        return out

    def __len__(self) -> int:
        return len(self._turns)

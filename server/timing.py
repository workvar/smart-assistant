"""
Per-turn latency instrumentation.

Each `/ws/converse` turn creates a `TurnTimer`, marks key phase
boundaries with `.mark(name)`, and emits a single compact log line at
the end:

  [timing] asr=212ms llm_ttft=489ms llm_total=1842ms tts_first=540ms total=2604ms

That single line tells the operator at a glance where time goes —
without spamming the journal with one log per phase.
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger("maya-server")


class TurnTimer:
    """Records monotonic timestamps for named phase boundaries."""

    def __init__(self) -> None:
        self._t0 = time.monotonic()
        self._marks: dict[str, float] = {}

    def mark(self, name: str) -> None:
        """Record the moment `name` finished, relative to turn start."""
        # Only record the FIRST occurrence of a name — useful for
        # things like `llm_ttft` (time-to-first-token) which can only
        # be measured once per turn.
        if name not in self._marks:
            self._marks[name] = time.monotonic() - self._t0

    def elapsed_ms(self, name: str) -> int:
        return int(self._marks.get(name, 0.0) * 1000)

    def total_ms(self) -> int:
        return int((time.monotonic() - self._t0) * 1000)

    def emit(self, prefix: str = "[timing]") -> None:
        """Log the recorded marks as one compact line."""
        parts = [f"{k}={int(v * 1000)}ms" for k, v in self._marks.items()]
        parts.append(f"total={self.total_ms()}ms")
        log.info(f"{prefix} " + " ".join(parts))

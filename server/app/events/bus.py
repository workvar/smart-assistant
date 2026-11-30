"""In-process publish/subscribe for activity and status events.

Producers (device sessions, ingest, training) call `publish()` from the event
loop or from worker threads. Consumers (GraphQL subscriptions) iterate
`subscribe()`. A bounded history lets a freshly opened admin page show what
happened in the last few minutes.
"""
from __future__ import annotations

import asyncio
import itertools
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Iterable, Optional

_ids = itertools.count(1)


@dataclass(frozen=True)
class Event:
    topic: str  # "device", "turn", "knowledge", "training", "system"
    kind: str  # e.g. "state", "transcript", "wake_rejected"
    data: dict[str, Any] = field(default_factory=dict)
    device_id: str = ""
    turn_id: str = ""
    id: int = field(default_factory=lambda: next(_ids))
    ts: float = field(default_factory=time.time)


class EventBus:
    def __init__(self, history: int = 500, queue_size: int = 1000):
        self._history: deque[Event] = deque(maxlen=history)
        self._subs: set[asyncio.Queue[Event]] = set()
        self._queue_size = queue_size
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Remember the main loop so worker threads can publish safely."""
        self._loop = loop

    def publish(self, topic: str, kind: str, data: dict[str, Any] | None = None,
                device_id: str = "", turn_id: str = "") -> Event:
        event = Event(topic, kind, data or {}, device_id, turn_id)
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is not None or self._loop is None:
            self._deliver(event)
        else:
            self._loop.call_soon_threadsafe(self._deliver, event)
        return event

    def _deliver(self, event: Event) -> None:
        self._history.append(event)
        for queue in list(self._subs):
            if queue.full():
                # A stalled browser tab must never block the audio path.
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(event)

    def recent(self, limit: int = 100, topics: Iterable[str] | None = None) -> list[Event]:
        wanted = set(topics) if topics else None
        items = [e for e in self._history if wanted is None or e.topic in wanted]
        return items[-limit:]

    async def subscribe(self, topics: Iterable[str] | None = None) -> AsyncIterator[Event]:
        wanted = set(topics) if topics else None
        queue: asyncio.Queue[Event] = asyncio.Queue(self._queue_size)
        self._subs.add(queue)
        try:
            while True:
                event = await queue.get()
                if wanted is None or event.topic in wanted:
                    yield event
        finally:
            self._subs.discard(queue)

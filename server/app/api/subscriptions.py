"""GraphQL subscriptions: live activity and device telemetry."""
from __future__ import annotations

import asyncio
from typing import AsyncGenerator, Optional

import strawberry
from strawberry.types import Info

from .context import services
from .types import Device, Event


@strawberry.type
class Subscription:
    @strawberry.subscription(description="Activity events as they happen.")
    async def events(self, info: Info, topics: Optional[list[str]] = None) -> AsyncGenerator[Event, None]:
        async for event in services(info).bus.subscribe(topics):
            yield Event.of(event)

    @strawberry.subscription(description="Device snapshots (state, mic level) several times a second.")
    async def telemetry(self, info: Info, interval_ms: int = 200) -> AsyncGenerator[list[Device], None]:
        s = services(info)
        delay = max(0.05, interval_ms / 1000)
        while True:
            yield [Device.of(d.snapshot()) for d in s.hub.all()] if s.hub else []
            await asyncio.sleep(delay)

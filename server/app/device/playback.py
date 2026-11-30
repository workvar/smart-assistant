"""Server-side view of what the Pi's speaker is doing.

Audio is paced to stay only `LEAD_S` ahead of real time. That keeps the Pi's
buffer short, so stopping is instant, and lets the server estimate which words
were actually heard when someone interrupts.
"""
from __future__ import annotations

import asyncio
import itertools
import time
from dataclasses import dataclass, field
from typing import Optional

from .link import DeviceLink
from .protocol import msg

LEAD_S = 1.2
BYTES_PER_SAMPLE = 2


@dataclass
class Stream:
    id: int
    rate: int
    kind: str
    first_send: Optional[float] = None
    sent_samples: int = 0
    finished: bool = False
    drained: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def sent_s(self) -> float:
        return self.sent_samples / self.rate

    def played_s(self) -> float:
        if self.first_send is None:
            return 0.0
        return min(self.sent_s, time.monotonic() - self.first_send)


class Playback:
    _ids = itertools.count(1)

    def __init__(self, link: DeviceLink):
        self.link = link
        self.current: Optional[Stream] = None

    @property
    def active(self) -> bool:
        return self.current is not None and not self.current.drained.is_set()

    def open(self, rate: int, kind: str = "speech") -> Stream:
        self.stop()
        stream = Stream(next(self._ids), rate, kind)
        self.current = stream
        self.link.send(msg("play_start", stream_id=stream.id, sample_rate=rate, kind=kind))
        return stream

    async def write(self, stream: Stream, pcm: bytes) -> None:
        if stream is not self.current or stream.drained.is_set():
            raise asyncio.CancelledError
        now = time.monotonic()
        if stream.first_send is None:
            stream.first_send = now
        ahead = stream.sent_s - (now - stream.first_send)
        if ahead > LEAD_S:
            await asyncio.sleep(ahead - LEAD_S)
        await self.link.send_audio(stream.id, pcm)
        stream.sent_samples += len(pcm) // BYTES_PER_SAMPLE

    def finish(self, stream: Stream) -> None:
        if not stream.finished:
            stream.finished = True
            self.link.send(msg("play_end", stream_id=stream.id))

    async def wait_drained(self, stream: Stream) -> None:
        """Wait for the Pi to report the buffer empty (with a safety timeout)."""
        remaining = max(0.0, stream.sent_s - stream.played_s())
        try:
            await asyncio.wait_for(stream.drained.wait(), timeout=remaining + 3.0)
        except asyncio.TimeoutError:
            stream.drained.set()

    def stop(self, fade_ms: int = 40) -> Optional[Stream]:
        stream = self.current
        if stream is None or stream.drained.is_set():
            return None
        self.link.drop_audio()
        self.link.send(msg("stop_audio", stream_id=stream.id, fade_ms=fade_ms))
        stream.drained.set()
        return stream

    def on_report(self, stream_id: int, event: str) -> None:
        stream = self.current
        if stream is None or stream.id != stream_id:
            return
        if event == "started" and stream.first_send is not None:
            # Re-anchor the clock to when sound actually came out.
            stream.first_send = max(stream.first_send, time.monotonic() - 0.05)
        if event in ("drained", "stopped"):
            stream.drained.set()

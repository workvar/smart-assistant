"""Outbound side of a device socket.

A single writer task owns `send_*` on the WebSocket. Control messages go in a
priority queue that always drains before audio, so `stop_audio` is never stuck
behind seconds of queued speech.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Optional

from .protocol import pack_audio

log = logging.getLogger("smart_assistant.device")


class DeviceLink:
    def __init__(self, ws: Any):
        self._ws = ws
        self._control: asyncio.Queue[str] = asyncio.Queue()
        self._audio: asyncio.Queue[bytes] = asyncio.Queue(maxsize=400)
        self._wake = asyncio.Event()
        self._task: Optional[asyncio.Task] = None
        self.closed = False

    def start(self) -> None:
        self._task = asyncio.create_task(self._writer(), name="device-writer")

    async def close(self) -> None:
        self.closed = True
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def send(self, message: dict[str, Any]) -> None:
        if self.closed:
            return
        self._control.put_nowait(json.dumps(message))
        self._wake.set()

    async def send_audio(self, stream_id: int, pcm: bytes) -> None:
        if self.closed:
            return
        await self._audio.put(pack_audio(stream_id, pcm))
        self._wake.set()

    def drop_audio(self) -> None:
        """Discard queued but unsent audio (after an interruption)."""
        while not self._audio.empty():
            self._audio.get_nowait()

    async def _writer(self) -> None:
        try:
            while True:
                await self._wake.wait()
                self._wake.clear()
                while not (self._control.empty() and self._audio.empty()):
                    if not self._control.empty():
                        await self._ws.send_text(self._control.get_nowait())
                    else:
                        await self._ws.send_bytes(self._audio.get_nowait())
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.info("device writer stopped: %s", exc)
            self.closed = True

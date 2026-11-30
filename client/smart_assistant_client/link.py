"""Persistent WebSocket to the server with reconnect and a liveness watchdog."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Callable

from . import __version__
from .protocol import AUDIO, FRAME_SAMPLES, MIC_RATE, pack_mic, unpack_audio

log = logging.getLogger("smart_assistant.link")
SILENCE_TIMEOUT_S = 15.0


class Link:
    def __init__(self, url: str, device_id: str,
                 on_message: Callable[[dict], None],
                 on_audio: Callable[[int, bytes], None],
                 on_connected: Callable[[bool], None],
                 stats: Callable[[], dict]):
        self.url = url
        self.device_id = device_id
        self._on_message = on_message
        self._on_audio = on_audio
        self._on_connected = on_connected
        self._stats = stats
        self._mic: asyncio.Queue[bytes] = asyncio.Queue(maxsize=64)
        self._ws = None
        self._seq = 0
        self.dropped = 0
        self.connected = False

    # ---- called from the audio thread through the loop -----------------------
    def push_mic(self, pcm: bytes) -> None:
        if not self.connected:
            return
        if self._mic.full():
            self._mic.get_nowait()  # keep latency bounded on a slow network
            self.dropped += 1
        self._mic.put_nowait(pcm)

    def send_json(self, message: dict) -> None:
        ws = self._ws
        if ws is not None and self.connected:
            asyncio.ensure_future(self._safe_send(ws, json.dumps(message)))

    async def _safe_send(self, ws, payload) -> None:
        try:
            await ws.send(payload)
        except Exception:  # noqa: BLE001
            pass

    # ---- connection loop ---------------------------------------------------
    async def run_forever(self) -> None:
        import websockets

        backoff = 0.5
        while True:
            try:
                async with websockets.connect(self.url, max_size=2 ** 22, ping_interval=None,
                                              open_timeout=5, close_timeout=2) as ws:
                    backoff = 0.5
                    await self._session(ws)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.warning("server unreachable (%s); retrying in %.1fs", exc, backoff)
            finally:
                if self.connected:
                    log.warning("disconnected from server")
                self._set_connected(False)
            await asyncio.sleep(backoff)
            backoff = min(10.0, backoff * 2)

    def _set_connected(self, value: bool) -> None:
        self.connected = value
        if not value:
            self._ws = None
            while not self._mic.empty():
                self._mic.get_nowait()
        self._on_connected(value)

    async def _session(self, ws) -> None:
        await ws.send(json.dumps({
            "type": "hello", "device_id": self.device_id, "version": __version__,
            "mic_rate": MIC_RATE, "frame_samples": FRAME_SAMPLES,
            "capabilities": {"leds": True, "volume": True},
        }))
        self._ws = ws
        self._set_connected(True)
        tasks = [asyncio.create_task(self._sender(ws)), asyncio.create_task(self._receiver(ws)),
                 asyncio.create_task(self._reporter(ws))]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if task.exception():
                    raise task.exception()  # type: ignore[misc]
        finally:
            for task in tasks:
                task.cancel()

    async def _sender(self, ws) -> None:
        while True:
            pcm = await self._mic.get()
            await ws.send(pack_mic(self._seq, pcm))
            self._seq += 1

    async def _receiver(self, ws) -> None:
        last = time.monotonic()
        while True:
            try:
                data = await asyncio.wait_for(ws.recv(), timeout=SILENCE_TIMEOUT_S)
            except asyncio.TimeoutError:
                raise ConnectionError(f"no data from server for {SILENCE_TIMEOUT_S:.0f}s (since {last:.0f})")
            last = time.monotonic()
            if isinstance(data, bytes):
                if data and data[0] == AUDIO:
                    self._on_audio(*unpack_audio(data))
            else:
                self._on_message(json.loads(data))

    async def _reporter(self, ws) -> None:
        while True:
            await asyncio.sleep(30)
            await ws.send(json.dumps({"type": "stats", **self._stats(), "dropped_frames": self.dropped}))

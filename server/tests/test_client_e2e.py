"""The real device client (client/smart_assistant_client) against the real server app.

Only the audio hardware is simulated: a coroutine feeds scripted microphone
audio and another pulls rendered speaker audio from the client's mixer.
"""
from __future__ import annotations

import asyncio
import os
import socket
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import uvicorn

from .fakes import WAKE_AMP, silence, tone

# The client lives in its own repository (mayaai-client). Clone it next to the
# server as ../client, or point SMART_ASSISTANT_CLIENT_DIR at it; otherwise
# this end-to-end test is skipped.
CLIENT_DIR = Path(os.environ.get("SMART_ASSISTANT_CLIENT_DIR",
                                 Path(__file__).resolve().parents[2] / "client"))
if not (CLIENT_DIR / "smart_assistant_client").is_dir():
    pytest.skip(f"device client not found at {CLIENT_DIR}", allow_module_level=True)
sys.path.insert(0, str(CLIENT_DIR))

from smart_assistant_client.device import Device  # noqa: E402
from smart_assistant_client.link import Link  # noqa: E402
from smart_assistant_client.mixer import Mixer  # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_server(services):
    from app.main import create_app

    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(services.config, services, load_models=False),
                                           host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    yield f"ws://127.0.0.1:{port}/ws/device"
    server.should_exit = True
    thread.join(timeout=5)


async def _conversation(url: str) -> tuple[list[str], int]:
    states: list[str] = []
    rendered = 0
    mixer = Mixer(lambda sid, ev: loop.call_soon_threadsafe(link.send_json, {
        "type": "playback", "stream_id": sid, "event": ev, "played_ms": 0}))
    device = Device(mixer, None)
    original = device.show_state

    def track(state: str) -> None:
        states.append(state)
        original(state)

    device.show_state = track  # type: ignore[method-assign]
    loop = asyncio.get_running_loop()
    link = Link(url, "e2e-pi", lambda m: device.handle(m, link.send_json), mixer.feed,
                lambda ok: None if ok else device.on_disconnect(), lambda: {})
    runner = asyncio.create_task(link.run_forever())

    async def speaker():
        nonlocal rendered
        while True:
            out = mixer.render(512)
            rendered += int(np.count_nonzero(np.frombuffer(out, np.int16)))
            await asyncio.sleep(512 / 22050 / 4)

    async def mic(pcm: np.ndarray):
        for i in range(0, len(pcm), 512):
            link.push_mic(pcm[i:i + 512].tobytes())
            await asyncio.sleep(0.032 / 4)

    spk = asyncio.create_task(speaker())
    for _ in range(100):
        if link.connected and "idle" in states:
            break
        await asyncio.sleep(0.05)
    await mic(silence(0.3))
    await mic(tone(WAKE_AMP, 0.6))
    await mic(silence(0.3))
    await mic(tone(5000, 1.0))
    await mic(silence(0.8))
    for _ in range(200):
        if "follow_up" in states:
            break
        await mic(silence(0.1))
    runner.cancel()
    spk.cancel()
    return states, rendered


def test_real_client_conversation(live_server):
    states, rendered = asyncio.run(_conversation(live_server))
    for expected in ("idle", "listening", "thinking", "speaking", "follow_up"):
        assert expected in states, states
    assert rendered > 0, "speaker never played anything"

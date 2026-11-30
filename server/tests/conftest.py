"""Shared fixtures: an app wired to fakes, and a scripted fake device."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.device.protocol import AUDIO, pack_mic  # noqa: E402
from app.events import EventBus  # noqa: E402
from app.knowledge.db import Database  # noqa: E402
from app.knowledge.service import KnowledgeService  # noqa: E402
from app.knowledge.store import DocumentStore  # noqa: E402
from app.services import Services, personalization  # noqa: E402
from app.settings import SettingsStore  # noqa: E402
from app.wake.registry import WakeModelRegistry  # noqa: E402
from app.wake.verifier import WakeVerifier  # noqa: E402

from .fakes import FakeAsr, FakeLlm, FakeTts, FakeVad, FakeWakeModel  # noqa: E402


@pytest.fixture
def services(tmp_path: Path) -> Services:
    profile = personalization.get_profile()
    config = Config(data_dir=tmp_path, admin_dist=tmp_path / "no-ui")
    bus = EventBus()
    settings = SettingsStore(tmp_path / "settings.json")
    settings.update({"audio": {"denoiser": "none", "highpass_hz": 0.0},
                     "listen": {"follow_up_s": 1.0, "end_silence_ms": 500, "no_speech_timeout_s": 2.0},
                     "barge_in": {"min_speech_ms": 300}})
    asr, tts, llm = FakeAsr(), FakeTts(), FakeLlm()
    knowledge = KnowledgeService(DocumentStore(Database(tmp_path / "k.db")), llm, bus)  # type: ignore[arg-type]
    registry = WakeModelRegistry(tmp_path / "wake_models", [], list(profile.wake.phrases))
    dummy = tmp_path / "dummy.onnx"
    dummy.write_bytes(b"onnx")
    registry.add(dummy, "Hello Smart Assistant", list(profile.wake.phrases), {})
    verifier = WakeVerifier(asr, profile.wake.phrases, profile.wake.confusables)  # type: ignore[arg-type]
    return Services(config, settings, bus, profile, asr, tts, llm, knowledge, registry, verifier,  # type: ignore[arg-type]
                    vad_factory=FakeVad, wake_loader=FakeWakeModel)


@pytest.fixture
def client(services):
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(services.config, services, load_models=False)
    with TestClient(app) as c:
        yield c


class FakeDevice:
    """Drives /ws/device like the Pi does, faster than real time."""

    def __init__(self, ws):
        self.ws = ws
        self.seq = 0
        self.messages: list[dict] = []
        self.audio_bytes = 0

    def hello(self) -> dict:
        self.ws.send_text(json.dumps({"type": "hello", "device_id": "test-pi", "version": "test",
                                      "mic_rate": 16000, "frame_samples": 512}))
        return self.wait_for("welcome")

    def send(self, pcm: np.ndarray, realtime: float = 0.0) -> None:
        for i in range(0, len(pcm), 512):
            self.ws.send_bytes(pack_mic(self.seq, pcm[i:i + 512].tobytes()))
            self.seq += 1
            if realtime:
                time.sleep(0.032 / realtime)

    def recv(self) -> dict | None:
        message = self.ws.receive()
        if message.get("bytes"):
            if message["bytes"][0] == AUDIO:
                self.audio_bytes += len(message["bytes"]) - 5
            return None
        if message.get("type") == "websocket.close" or "text" not in message:
            seen = [m.get("state", m["type"]) for m in self.messages]
            raise AssertionError(f"socket closed: {message}; seen {seen}")
        data = json.loads(message["text"])
        self.messages.append(data)
        if data["type"] == "play_end":
            self.ws.send_text(json.dumps({"type": "playback", "stream_id": data["stream_id"],
                                          "event": "drained", "played_ms": 0}))
        return data

    def wait_for(self, kind: str, state: str | None = None, limit: int = 4000) -> dict:
        for _ in range(limit):
            data = self.recv()
            if data and data["type"] == kind and (state is None or data.get("state") == state):
                return data
        raise AssertionError(f"never received {kind} {state or ''}; got {[m['type'] for m in self.messages[-20:]]}")

    def states(self) -> list[str]:
        return [m["state"] for m in self.messages if m["type"] == "state"]

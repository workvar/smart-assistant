"""End-to-end conversations over /ws/device with a scripted fake Pi."""
from __future__ import annotations

from .conftest import FakeDevice
from .fakes import WAKE_AMP, silence, tone


def connect(client):
    ws = client.websocket_connect("/ws/device")
    return ws


def test_rejects_bad_handshake(client):
    with client.websocket_connect("/ws/device") as ws:
        ws.send_text('{"type": "nope"}')
        assert "handshake failed" in ws.receive_json()["message"]


def test_full_turn_wake_listen_answer_follow_up(client, services):
    with client.websocket_connect("/ws/device") as ws:
        dev = FakeDevice(ws)
        dev.hello()
        dev.wait_for("state", "idle")
        dev.send(silence(0.5))
        dev.send(tone(WAKE_AMP, 0.6))
        dev.wait_for("state", "listening")
        dev.send(silence(0.3))
        dev.send(tone(5000, 1.2))
        dev.send(silence(0.8))
        dev.wait_for("state", "thinking")
        start = dev.wait_for("play_start")
        dev.wait_for("state", "speaking")
        dev.wait_for("play_end")
        dev.wait_for("state", "follow_up")
        assert start["sample_rate"] == 22050
        assert dev.audio_bytes > 0
        question = services.llm.requests[-1][-1]["content"]
        assert "what are the hostel fees" in question
        assert "hello smart assistant" not in question.lower()
        kinds = [e.kind for e in services.bus.recent(100, ["turn"])]
        for expected in ("wake_detected", "wake_verified", "transcript", "knowledge", "turn_done"):
            assert expected in kinds
        dev.wait_for("state", "idle")  # follow-up window expires


def test_wake_rejected_when_verifier_hears_other_words(client, services):
    services.settings.update({"wake": {"verify": True}})
    with client.websocket_connect("/ws/device") as ws:
        dev = FakeDevice(ws)
        dev.hello()
        dev.wait_for("state", "idle")
        # The detector fires on the wake tone, but the recogniser hears sports talk
        # because the tone is mixed into a longer clip at a different level.
        services.asr.transcribe = lambda pcm, prompt=None, language=None: __import__(
            "app.speech.asr", fromlist=["AsrResult"]).AsrResult("tell me about sports", "en", 0.1, -0.2)
        dev.send(tone(WAKE_AMP, 0.6))
        dev.wait_for("state", "waking")
        dev.wait_for("state", "idle")
        kinds = [e.kind for e in services.bus.recent(50, ["turn"])]
        assert "wake_rejected" in kinds


def test_follow_up_without_wake_word(client, services):
    with client.websocket_connect("/ws/device") as ws:
        dev = FakeDevice(ws)
        dev.hello()
        dev.send(tone(WAKE_AMP, 0.6))
        dev.wait_for("state", "listening")
        dev.send(silence(0.3))
        dev.send(tone(5000, 1.0))
        dev.send(silence(0.8))
        dev.wait_for("state", "follow_up")
        dev.send(tone(6000, 1.0))  # no wake word
        dev.send(silence(0.8))
        dev.wait_for("state", "listening")
        dev.wait_for("state", "follow_up")
        last = services.llm.requests[-1]
        assert "what about the library" in last[-1]["content"]
        assert any(m["role"] == "assistant" for m in last[:-1]), "history carried into follow-up"


def test_stop_command_in_follow_up_does_not_answer(client, services):
    with client.websocket_connect("/ws/device") as ws:
        dev = FakeDevice(ws)
        dev.hello()
        dev.send(tone(WAKE_AMP, 0.6))
        dev.wait_for("state", "listening")
        dev.send(silence(0.3))
        dev.send(tone(5000, 1.0))
        dev.send(silence(0.8))
        dev.wait_for("state", "follow_up")
        calls = len(services.llm.requests)
        dev.send(tone(7000, 0.6))  # "stop"
        dev.send(silence(0.8))
        cue = dev.wait_for("cue")
        assert cue["name"] in ("stop_ack", "wake")
        dev.wait_for("state", "follow_up")
        assert len(services.llm.requests) == calls


def test_barge_in_while_speaking_cancels_and_relates(client, services):
    services.llm.reply = " ".join(["The hostel has many rooms and facilities."] * 12)
    with client.websocket_connect("/ws/device") as ws:
        dev = FakeDevice(ws)
        dev.hello()
        dev.send(tone(WAKE_AMP, 0.6))
        dev.wait_for("state", "listening")
        dev.send(silence(0.3))
        dev.send(tone(5000, 1.0))
        dev.send(silence(0.8))
        dev.wait_for("state", "speaking")
        dev.send(silence(0.4), realtime=4)    # echo floor learning
        dev.send(tone(6000, 1.2), realtime=4)  # "and what about the library"
        dev.wait_for("duck")
        stop = dev.wait_for("stop_audio")
        assert stop["stream_id"] > 0
        dev.wait_for("state", "listening")
        dev.send(silence(0.8))
        dev.wait_for("state", "speaking")
        content = services.llm.requests[-1][-1]["content"]
        assert "library" in content
        assert "interrupted your answer" in content  # classified as related
        kinds = [e.kind for e in services.bus.recent(200, ["turn"])]
        assert "barge_in" in kinds and "interrupt_classified" in kinds


def test_speaking_again_while_thinking_merges_request(client, services):
    services.llm.delay = 1.5  # slow model: user adds words before the answer starts
    with client.websocket_connect("/ws/device") as ws:
        dev = FakeDevice(ws)
        dev.hello()
        dev.send(tone(WAKE_AMP, 0.6))
        dev.wait_for("state", "listening")
        dev.send(silence(0.3))
        dev.send(tone(5000, 1.0))
        dev.send(silence(0.8))
        dev.wait_for("state", "thinking")
        dev.send(tone(6000, 1.0), realtime=8)
        dev.wait_for("state", "listening")
        services.llm.delay = 0
        dev.send(silence(0.8))
        dev.wait_for("state", "speaking")
        content = services.llm.requests[-1][-1]["content"]
        assert "hostel fees" in content and "library" in content

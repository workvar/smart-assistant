"""Device: applying server commands."""
from __future__ import annotations

from smart_assistant_client.config import load_config
from smart_assistant_client.device import Device
from smart_assistant_client.mixer import Mixer
from smart_assistant_client.protocol import AUDIO, pack_mic, unpack_audio


class FakeLeds:
    def __init__(self):
        self.patterns = []
        self.flashes = []

    def show(self, pattern):
        self.patterns.append(pattern)

    def flash(self, color, ms):
        self.flashes.append((color, ms))


def make():
    mixer = Mixer(lambda sid, ev: None)
    leds = FakeLeds()
    return Device(mixer, leds), mixer, leds


def test_starts_offline_and_follows_state():
    device, _, leds = make()
    assert device.state == "offline"
    device.handle({"type": "state", "state": "listening"}, lambda m: None)
    assert device.state == "listening"
    assert len(leds.patterns) == 2


def test_ping_is_answered_with_pong():
    device, _, _ = make()
    sent = []
    device.handle({"type": "ping", "t": 123.0}, sent.append)
    assert sent == [{"type": "pong", "t": 123.0}]


def test_playback_commands_drive_mixer():
    device, mixer, _ = make()
    device.handle({"type": "play_start", "stream_id": 7, "sample_rate": 22050}, lambda m: None)
    assert mixer.stream_id == 7
    device.handle({"type": "volume", "level": 0.4}, lambda m: None)
    assert mixer.volume == 0.4
    device.handle({"type": "stop_audio", "stream_id": 7, "fade_ms": 10}, lambda m: None)
    mixer.render(512)
    assert mixer.stream_id is None


def test_led_flash_and_disconnect():
    device, _, leds = make()
    device.handle({"type": "led", "color": "green", "ms": 500}, lambda m: None)
    assert leds.flashes and leds.flashes[0][1] == 500
    device.on_disconnect()
    assert device.state == "offline"


def test_unknown_cue_is_ignored():
    device, mixer, _ = make()
    device.handle({"type": "cue", "name": "does-not-exist"}, lambda m: None)
    assert not mixer.busy


def test_protocol_round_trip():
    frame = pack_mic(5, b"\x01\x00" * 4)
    assert frame[0] == 1
    audio = bytes([AUDIO]) + (9).to_bytes(4, "little") + b"\x02\x00"
    assert unpack_audio(audio) == (9, b"\x02\x00")


def test_config_defaults_and_overrides(tmp_path):
    ini = tmp_path / "c.ini"
    ini.write_text("[SERVER]\nhost = 10.0.0.5\nport = 9000\n[LED]\nnum_pixels = auto\n")
    cfg = load_config(ini)
    assert cfg.server_url == "ws://10.0.0.5:9000/ws/device"
    assert cfg.led_pixels == 300
    assert load_config(tmp_path / "missing.ini").server_url.endswith("/ws/device")

"""Client settings from config.ini (all keys optional)."""
from __future__ import annotations

import configparser
import socket
from dataclasses import dataclass
from pathlib import Path

CLIENT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class ClientConfig:
    server_url: str = "ws://localhost:8000/ws/device"
    device_id: str = socket.gethostname()
    input_device: int = -1
    output_device: int = -1
    mic_gain: float = 1.0
    output_rate: int = 22050
    leds_enabled: bool = True
    led_pixels: int = 8
    led_brightness: float = 0.3
    log_level: str = "INFO"


def _pixels(value: str) -> int:
    return 300 if value.strip().lower() in ("n", "auto", "long", "max") else int(value)


def load_config(path: str | Path | None = None) -> ClientConfig:
    cp = configparser.ConfigParser()
    ini = Path(path) if path else CLIENT_DIR / "config.ini"
    if ini.exists():
        cp.read(ini, encoding="utf-8")

    def get(section: str, key: str, default: str) -> str:
        if cp.has_section(section):
            value = cp[section].get(key, "").strip()
            if value:
                return value
        return default

    d = ClientConfig()
    host = get("SERVER", "host", "localhost")
    port = get("SERVER", "port", "8000")
    scheme = "wss" if get("SERVER", "tls", "false").lower() == "true" else "ws"
    return ClientConfig(
        server_url=get("SERVER", "url", f"{scheme}://{host}:{port}/ws/device"),
        device_id=get("DEVICE", "id", d.device_id),
        input_device=int(get("AUDIO", "device_index", "-1")),
        output_device=int(get("AUDIO", "output_device_index", "-1")),
        mic_gain=float(get("AUDIO", "mic_gain", "1.0")),
        leds_enabled=get("LED", "enabled", "true").lower() == "true",
        led_pixels=_pixels(get("LED", "num_pixels", "8")),
        led_brightness=float(get("LED", "brightness", "0.3")),
        log_level=get("LOGGING", "level", "INFO").upper(),
    )

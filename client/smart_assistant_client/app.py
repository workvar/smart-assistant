"""Wire microphone, speaker, LEDs and the server link together."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from .config import ClientConfig
from .device import Device
from .leds import LedStrip
from .link import Link
from .mixer import Mixer

log = logging.getLogger("smart_assistant")


def cpu_temp() -> float | None:
    path = Path("/sys/class/thermal/thermal_zone0/temp")
    try:
        return round(int(path.read_text().strip()) / 1000, 1)
    except (OSError, ValueError):
        return None


async def run(cfg: ClientConfig) -> None:
    from .audio_io import AudioIO

    loop = asyncio.get_running_loop()
    leds = LedStrip(cfg.led_pixels, cfg.led_brightness, cfg.leds_enabled)
    link: Link

    def report(stream_id: int, event: str) -> None:
        # Called from the audio thread.
        loop.call_soon_threadsafe(link.send_json, {"type": "playback", "stream_id": stream_id,
                                                   "event": event, "played_ms": 0})

    mixer = Mixer(report, rate=cfg.output_rate)
    device = Device(mixer, leds)
    audio: AudioIO | None = None

    def on_connected(ok: bool) -> None:
        if not ok:
            device.on_disconnect()

    link = Link(
        cfg.server_url, cfg.device_id,
        on_message=lambda m: device.handle(m, link.send_json),
        on_audio=mixer.feed,
        on_connected=on_connected,
        stats=lambda: {"cpu_temp": cpu_temp(), "xruns": audio.xruns if audio else 0,
                       "volume": mixer.volume},
    )
    audio = AudioIO(mixer, lambda pcm: loop.call_soon_threadsafe(link.push_mic, pcm),
                    cfg.input_device, cfg.output_device, cfg.mic_gain)
    log.info("Maya device %s -> %s", cfg.device_id, cfg.server_url)
    try:
        await link.run_forever()
    finally:
        audio.close()
        leds.close()

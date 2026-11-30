"""Cycle through every LED state so wiring and colours can be checked."""
from __future__ import annotations

import time

from .config import ClientConfig
from .leds import STATE_PATTERNS, LedStrip


def run_led_test(cfg: ClientConfig, seconds: float = 2.5) -> None:
    strip = LedStrip(cfg.led_pixels, cfg.led_brightness, enabled=True)
    try:
        for name, pattern in STATE_PATTERNS.items():
            print(f"  {name}")
            strip.show(pattern)
            time.sleep(seconds)
    finally:
        strip.close()

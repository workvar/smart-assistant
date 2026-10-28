#!/usr/bin/env python3
"""
RGB LED health test.

Runs through every state used by client.py — solid R/G/B/W, the pulsing
green "thinking" animation, the rainbow chase, and the birthday-palette
chase — so you can verify wiring, channel polarity, and timing before
launching the main client.

Usage:
    python rgb_test.py
    python rgb_test.py --num-pixels 60
    python rgb_test.py --num-pixels n        # long-strip default (300)
    python rgb_test.py --hold 1.5            # shorter dwell per step

Reads `[LED]` from config.ini for defaults; CLI flags override.

Exit codes:
    0  every step completed
    1  hardware unavailable (lib not installed or no SPI device)
    2  config or argument error
"""

from __future__ import annotations

import argparse
import configparser
import logging
import sys
import time
from pathlib import Path

from led_controller import (
    LEDController,
    BLUE, GREEN, OFF, RED,
    _HARDWARE_OK,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("rgb-test")

WHITE = (255, 255, 255)
LONG_STRIP_DEFAULT = 300


def parse_pixels(raw: str) -> int:
    raw = raw.strip().lower()
    if raw in ("n", "auto", "long", "max"):
        return LONG_STRIP_DEFAULT
    return int(raw)


def step(name: str, action, hold: float) -> None:
    log.info(f">>> {name}  ({hold:.1f}s)")
    action()
    time.sleep(hold)


def main() -> int:
    ap = argparse.ArgumentParser(description="Maya AI — RGB LED health test")
    ap.add_argument("--config", default="config.ini",
                    help="Path to config.ini (defaults to ./config.ini)")
    ap.add_argument("--num-pixels", default=None,
                    help="Override num_pixels. Accepts an integer or n/auto/long/max")
    ap.add_argument("--brightness", type=float, default=None,
                    help="Override brightness (0.0 – 1.0)")
    ap.add_argument("--hold", type=float, default=2.5,
                    help="Seconds to hold each solid colour (default 2.5)")
    ap.add_argument("--anim", type=float, default=4.5,
                    help="Seconds to run each animation (default 4.5)")
    args = ap.parse_args()

    # ---- resolve config ----
    cfg = configparser.ConfigParser()
    cfg_path = Path(args.config)
    if cfg_path.exists():
        cfg.read(cfg_path)
    led_cfg = cfg["LED"] if cfg.has_section("LED") else {}

    raw_pixels = args.num_pixels if args.num_pixels is not None else led_cfg.get("num_pixels", "8")
    try:
        num_pixels = parse_pixels(str(raw_pixels))
    except ValueError as e:
        log.error(f"Invalid --num-pixels: {raw_pixels!r} ({e})")
        return 2
    brightness = (
        args.brightness
        if args.brightness is not None
        else float(led_cfg.get("brightness", "0.3"))
    )

    log.info(f"num_pixels={num_pixels}  brightness={brightness}  "
             f"hardware={'OK' if _HARDWARE_OK else 'no-op'}")

    led = LEDController(num_pixels=num_pixels, brightness=brightness)

    try:
        # Solids — verify each colour channel + overall wiring.
        step("Solid RED   (server-down indicator)",  lambda: led.set_solid(RED),    args.hold)
        step("Solid GREEN (channel test)",           lambda: led.set_solid(GREEN),  args.hold)
        step("Solid BLUE  (listening state)",        lambda: led.set_solid(BLUE),   args.hold)
        step("Solid WHITE (R+G+B together)",         lambda: led.set_solid(WHITE),  args.hold)

        # Animations — verify timing, threading, and stop semantics.
        step("Pulsing GREEN (thinking)",             led.set_thinking,              args.anim)
        step("RAINBOW chase (party time)",           led.set_party,                 args.anim)
        step("BIRTHDAY palette chase",               led.set_birthday,              args.anim)

        # Idle — should land on OFF (server reachable assumed in test).
        step("Idle (clear → OFF)",                   led.clear_active,              1.0)

        log.info("OK — all LED states completed.")
        return 0 if _HARDWARE_OK else 1
    except KeyboardInterrupt:
        log.info("Interrupted.")
        return 0
    finally:
        led.shutdown()


if __name__ == "__main__":
    sys.exit(main())

"""Entry point: python -m smart_assistant_client [--config config.ini] [--list-devices]."""
from __future__ import annotations

import argparse
import asyncio
import logging

from .config import load_config


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart Assistant thin device client")
    parser.add_argument("--config", default=None, help="path to config.ini")
    parser.add_argument("--list-devices", action="store_true", help="print audio devices and exit")
    parser.add_argument("--led-test", action="store_true", help="cycle the LED states and exit")
    parser.add_argument("--server", default=None, help="override server url, e.g. ws://192.168.1.20:8000/ws/device")
    args = parser.parse_args()

    if args.list_devices:
        from .audio_io import list_devices

        print(list_devices())
        return

    cfg = load_config(args.config)
    if args.led_test:
        from .led_test import run_led_test

        run_led_test(cfg)
        return
    if args.server:
        from dataclasses import replace

        cfg = replace(cfg, server_url=args.server)
    logging.basicConfig(level=getattr(logging, cfg.log_level, logging.INFO),
                        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s", datefmt="%H:%M:%S")
    from .app import run

    try:
        asyncio.run(run(cfg))
    except KeyboardInterrupt:
        pass


main()

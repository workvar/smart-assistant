"""WS2812 LED strip on SPI (GPIO 10), with a no-op fallback off the Pi.

One background thread renders the current pattern. Patterns are tiny
functions of time, so switching state is just swapping a reference.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from typing import Callable, Optional, Tuple

log = logging.getLogger("smart_assistant.leds")
Color = Tuple[int, int, int]
Pattern = Callable[[float, int, int], Color]  # (seconds, pixel index, pixel count) -> color

COLORS: dict[str, Color] = {
    "off": (0, 0, 0), "red": (255, 0, 0), "green": (0, 200, 40), "blue": (0, 60, 255),
    "soft_blue": (0, 25, 110), "violet": (120, 0, 255), "cyan": (0, 180, 255),
    "amber": (255, 120, 0), "white": (160, 160, 160),
}


def solid(color: Color) -> Pattern:
    return lambda t, i, n: color


def pulse(color: Color, period: float = 1.4) -> Pattern:
    def f(t, i, n):
        k = 0.15 + 0.85 * (0.5 - 0.5 * math.cos(2 * math.pi * t / period))
        return tuple(int(c * k) for c in color)  # type: ignore[return-value]
    return f


def chase(color: Color, period: float = 1.0) -> Pattern:
    def f(t, i, n):
        head = (t / period * n) % max(1, n)
        dist = min(abs(i - head), n - abs(i - head))
        k = max(0.1, 1.0 - dist / 2.5)
        return tuple(int(c * k) for c in color)  # type: ignore[return-value]
    return f


class LedStrip:
    def __init__(self, pixels: int, brightness: float, enabled: bool = True):
        self.n = pixels
        self._pixels = None
        if enabled:
            try:
                import board
                from neopixel_spi import GRB, NeoPixel_SPI

                self._pixels = NeoPixel_SPI(board.SPI(), pixels, brightness=brightness,
                                            auto_write=False, pixel_order=GRB)
                log.info("LED strip ready: %d pixels", pixels)
            except Exception as exc:  # noqa: BLE001
                log.info("LEDs unavailable (%s); running without them", exc)
        self._pattern: Pattern = solid(COLORS["off"])
        self._override: Optional[tuple[float, Pattern]] = None
        self._since = time.monotonic()
        self._last: list = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="leds")
        self._thread.start()

    def show(self, pattern: Pattern) -> None:
        self._pattern = pattern
        self._since = time.monotonic()

    def flash(self, color: Color, ms: int) -> None:
        """Temporarily override the pattern (e.g. sample accepted / rejected)."""
        self._override = (time.monotonic() + ms / 1000, pulse(color, 0.35))

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1)
        self._write(lambda t, i, n: (0, 0, 0), 0.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            now = time.monotonic()
            pattern = self._pattern
            if self._override is not None:
                until, override = self._override
                if now < until:
                    pattern = override
                else:
                    self._override = None
            self._write(pattern, now - self._since)
            self._stop.wait(0.03)

    def _write(self, pattern: Pattern, t: float) -> None:
        if self._pixels is None:
            return
        try:
            colors = [pattern(t, i, self.n) for i in range(self.n)]
            if colors == self._last:
                return  # static pattern: nothing to push down the wire
            for i, color in enumerate(colors):
                self._pixels[i] = color
            self._pixels.show()
            self._last = colors
        except Exception as exc:  # noqa: BLE001
            log.warning("LED write failed: %s", exc)
            self._pixels = None


STATE_PATTERNS: dict[str, Pattern] = {
    "offline": solid(COLORS["red"]),
    "idle": solid(COLORS["off"]),
    "waking": solid(COLORS["soft_blue"]),
    "listening": solid(COLORS["blue"]),
    "thinking": pulse(COLORS["violet"], 1.2),
    "speaking": chase(COLORS["cyan"], 1.1),
    "follow_up": pulse(COLORS["soft_blue"], 2.4),
    "training": solid(COLORS["amber"]),
    "error": pulse(COLORS["red"], 0.5),
}

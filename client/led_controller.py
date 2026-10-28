"""
Addressable RGB LED controller (WS2812 / NeoPixel).

Driven over SPI on GPIO 10 (header pin 19) so it doesn't conflict with
the Pi's 3.5mm audio output (which uses PWM). No root required.

Animations run in a background thread so callers can switch states
without blocking the main wake-word loop.

If the hardware library isn't installed (e.g. dev machine), this falls
back to a no-op stub so the rest of the app still works.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import Optional, Tuple

log = logging.getLogger("maya-client")

# ---------- hardware import (best-effort) ----------
# On Linux/Pi: imports succeed and we drive real hardware.
# On macOS/Windows: `import board` raises NotImplementedError because
#   adafruit-blinka can't detect a supported board. Catch broadly so the
#   rest of the app keeps running with a no-op LED stub.
try:
    import board
    from neopixel_spi import NeoPixel_SPI, GRB
    _HARDWARE_OK = True
except Exception as e:
    log.info(f"LED hardware unavailable ({e}); LEDs run as no-op")
    _HARDWARE_OK = False

# ---------- colours ----------
Color = Tuple[int, int, int]
OFF: Color   = (0, 0, 0)
RED: Color   = (255, 0, 0)
GREEN: Color = (0, 255, 0)
BLUE: Color  = (0, 0, 255)


class LEDController:
    """Single-strip controller with priority-based state transitions.

    The "idle" colour is shown whenever no active animation is running.
    It's OFF normally, and RED when the server has been marked unreachable
    — so end-of-recording transitions back to RED instead of OFF if the
    server is still down.
    """

    def __init__(self, num_pixels: int = 8, brightness: float = 0.3):
        self._num = num_pixels
        self._brightness = brightness
        self._pixels = None
        self._lock = threading.Lock()
        self._anim_thread: Optional[threading.Thread] = None
        self._stop_anim = threading.Event()
        self._server_ok = True

        if _HARDWARE_OK:
            try:
                spi = board.SPI()
                self._pixels = NeoPixel_SPI(
                    spi, num_pixels,
                    brightness=brightness,
                    auto_write=False,
                    pixel_order=GRB,
                )
                # Clear immediately on init so cold-boot starts from a known
                # dark state. Without this, WS2812 latches retain whatever
                # was last shifted in (or random data if the line floated)
                # and you get the classic "stuck on blue" symptom.
                self._pixels.fill(OFF)
                self._pixels.show()
                log.info(f"LED controller ready: {num_pixels} px on SPI/GPIO 10")
            except Exception as e:
                log.warning(f"LED hardware init failed: {e}")
                self._pixels = None

    # ------------------------------------------------------------------ #
    # primitives
    # ------------------------------------------------------------------ #
    def _fill(self, color: Color) -> None:
        if self._pixels is None:
            return
        with self._lock:
            self._pixels.fill(color)
            self._pixels.show()

    def _stop_animation(self) -> None:
        self._stop_anim.set()
        if self._anim_thread is not None:
            self._anim_thread.join(timeout=2)
            self._anim_thread = None
        self._stop_anim.clear()

    def _start_animation(self, target, *args) -> None:
        self._stop_animation()
        self._anim_thread = threading.Thread(target=target, args=args, daemon=True)
        self._anim_thread.start()

    def _idle_color(self) -> Color:
        return OFF if self._server_ok else RED

    # ------------------------------------------------------------------ #
    # public state API
    # ------------------------------------------------------------------ #
    def set_solid(self, color: Color) -> None:
        """Stop any running animation and hold a single colour.

        Useful for tests and one-off colour states. State-machine code
        in client.py should prefer the named helpers (set_listening, etc.)
        so the meaning of each colour stays in one place.
        """
        self._stop_animation()
        self._fill(color)

    def set_listening(self) -> None:
        """Solid blue — wake word fired, recording user speech."""
        self.set_solid(BLUE)

    def set_thinking(self) -> None:
        """Pulsing green — waiting on server response."""
        self._start_animation(self._pulse_loop, GREEN, 1.4)

    def set_party(self) -> None:
        """Continuously rotating rainbow — 'It's Party Time'."""
        self._start_animation(self._rainbow_loop, 4.0)

    def set_birthday(self) -> None:
        """Cycling palette of party colours — 'Sing Happy Birthday'."""
        self._start_animation(self._birthday_loop)

    def clear_active(self) -> None:
        """End the active animation; return to OFF or RED-if-server-down."""
        self._stop_animation()
        self._fill(self._idle_color())

    def set_server_reachable(self, ok: bool) -> None:
        """Health-monitor callback. Updates the idle colour and applies it
        immediately if no active animation is running."""
        if ok == self._server_ok:
            return
        self._server_ok = ok
        log.info(f"LED idle state: {'OFF' if ok else 'RED (server down)'}")
        if self._anim_thread is None or not self._anim_thread.is_alive():
            self._fill(self._idle_color())

    def shutdown(self) -> None:
        self._stop_animation()
        try:
            self._fill(OFF)
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # animation loops
    # ------------------------------------------------------------------ #
    def _pulse_loop(self, color: Color, period: float) -> None:
        if self._pixels is None:
            self._stop_anim.wait()
            return
        steps = 50
        while not self._stop_anim.is_set():
            for i in range(steps):
                if self._stop_anim.is_set():
                    return
                # half-cosine 0→1→0
                k = 0.5 - 0.5 * math.cos(2 * math.pi * i / (steps - 1))
                with self._lock:
                    self._pixels.fill(tuple(int(c * k) for c in color))
                    self._pixels.show()
                time.sleep(period / steps)

    def _rainbow_loop(self, period: float) -> None:
        if self._pixels is None:
            self._stop_anim.wait()
            return
        steps = 256
        while not self._stop_anim.is_set():
            for j in range(steps):
                if self._stop_anim.is_set():
                    return
                with self._lock:
                    for i in range(self._num):
                        self._pixels[i] = _wheel((i * 256 // self._num + j) & 255)
                    self._pixels.show()
                time.sleep(period / steps)

    def _birthday_loop(self) -> None:
        if self._pixels is None:
            self._stop_anim.wait()
            return
        # Festive cycling palette (pink/yellow/cyan/orange/purple) chasing
        # along the strip — feels like a birthday-cake light-up.
        palette = [
            (255, 105, 180),  # pink
            (255, 255,   0),  # yellow
            (  0, 255, 255),  # cyan
            (255, 165,   0),  # orange
            (138,  43, 226),  # purple
        ]
        offset = 0
        while not self._stop_anim.is_set():
            with self._lock:
                for i in range(self._num):
                    self._pixels[i] = palette[(i + offset) % len(palette)]
                self._pixels.show()
            offset += 1
            # Sleep in small slices so stop is responsive.
            for _ in range(4):
                if self._stop_anim.is_set():
                    return
                time.sleep(0.1)


# ---------------------------------------------------------------------- #
def _wheel(pos: int) -> Color:
    """0-255 → RGB rainbow point."""
    if pos < 85:
        return (pos * 3, 255 - pos * 3, 0)
    if pos < 170:
        pos -= 85
        return (255 - pos * 3, 0, pos * 3)
    pos -= 170
    return (0, pos * 3, 255 - pos * 3)

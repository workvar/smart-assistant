"""Apply server commands to the speaker, LEDs and local state.

Kept free of networking so it can be tested with a fake connection.
"""
from __future__ import annotations

import logging
from typing import Callable

from .cues import build_cues
from .leds import COLORS, STATE_PATTERNS, LedStrip
from .mixer import Mixer

log = logging.getLogger("smart_assistant.device")
Send = Callable[[dict], None]


class Device:
    def __init__(self, mixer: Mixer, leds: LedStrip | None):
        self.mixer = mixer
        self.leds = leds
        self.state = "offline"
        self._cues = build_cues(mixer.rate)
        self.show_state("offline")

    def show_state(self, state: str) -> None:
        if state != self.state:
            log.info("state: %s", state)
        self.state = state
        if self.leds is not None:
            self.leds.show(STATE_PATTERNS.get(state, STATE_PATTERNS["idle"]))

    def on_disconnect(self) -> None:
        self.mixer.stop(None, fade_ms=30)
        self.mixer.unduck()
        self.show_state("offline")

    def handle(self, msg: dict, send: Send) -> None:
        kind = msg.get("type")
        if kind == "state":
            self.show_state(str(msg.get("state", "idle")))
        elif kind == "play_start":
            if int(msg.get("sample_rate", self.mixer.rate)) != self.mixer.rate:
                log.warning("server audio rate %s != %s", msg.get("sample_rate"), self.mixer.rate)
            self.mixer.start(int(msg["stream_id"]))
        elif kind == "play_end":
            self.mixer.end(int(msg["stream_id"]))
        elif kind == "stop_audio":
            sid = msg.get("stream_id")
            self.mixer.stop(int(sid) if sid is not None else None, int(msg.get("fade_ms", 40)))
        elif kind == "duck":
            self.mixer.duck(float(msg.get("level", 0.3)))
        elif kind == "unduck":
            self.mixer.unduck()
        elif kind == "volume":
            self.mixer.set_volume(float(msg.get("level", 0.8)))
        elif kind == "cue":
            pcm = self._cues.get(str(msg.get("name")))
            if pcm:
                self.mixer.cue(pcm)
        elif kind == "led" and self.leds is not None:
            color = COLORS.get(str(msg.get("color")), COLORS["white"])
            self.leds.flash(color, int(msg.get("ms", 600)))
        elif kind == "ping":
            send({"type": "pong", "t": msg.get("t")})
        elif kind == "welcome":
            log.info("connected to server %s", msg.get("server_version"))
        elif kind == "error":
            log.error("server error: %s", msg.get("message"))

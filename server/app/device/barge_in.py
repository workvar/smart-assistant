"""Detect a person talking over the assistant while it speaks.

The microphone always hears the speaker. To tell a person from that echo, the
detector learns the echo level while playback runs and nobody is talking,
then requires speech that is both confidently voiced (stricter VAD threshold)
and clearly louder than that echo, for a sustained stretch.
"""
from __future__ import annotations

from typing import Optional

from ..audio.levels import LevelMeter
from ..audio.pcm import SAMPLE_RATE
from ..settings import BargeInSettings


class BargeInDetector:
    def __init__(self, levels: LevelMeter):
        self.levels = levels
        self.reset()

    def reset(self) -> None:
        self._run = 0
        self._run_start: Optional[int] = None
        self._loud_frames = 0
        self._frames = 0
        self.levels.reset_echo()

    def feed(self, vad: float, level_db: float, frame_end: int, frame_len: int,
             cfg: BargeInSettings) -> Optional[int]:
        """Returns the start sample of a barge-in candidate, or None."""
        self._frames += 1
        if self._frames <= 8:
            # First ~250 ms of playback: just learn the echo level.
            self.levels.update_echo(level_db)
            return None
        loud = level_db >= self.levels.echo_db + cfg.echo_margin_db
        if vad >= cfg.vad_threshold and loud:
            if self._run_start is None:
                self._run_start = frame_end - frame_len
            self._run += frame_len
        else:
            if vad < 0.3:
                self.levels.update_echo(level_db)
            # Allow one short dip inside a phrase before giving up.
            self._run = max(0, self._run - frame_len * 2)
            if self._run == 0:
                self._run_start = None
        if self._run >= cfg.min_speech_ms * SAMPLE_RATE / 1000 and self._run_start is not None:
            start = self._run_start
            self._run, self._run_start = 0, None
            return start
        return None

"""Running level statistics for one device's microphone."""
from __future__ import annotations

from .pcm import dbfs


class LevelMeter:
    """Tracks the current level and a slow noise floor (both in dBFS)."""

    def __init__(self) -> None:
        self.level_db = -100.0
        self.floor_db = -60.0
        self.echo_db = -100.0  # level seen while the assistant speaks and nobody else does

    def update(self, frame, is_speech: bool) -> float:
        level = dbfs(frame)
        self.level_db = 0.6 * self.level_db + 0.4 * level
        if not is_speech:
            rate = 0.2 if level < self.floor_db else 0.01
            self.floor_db += rate * (level - self.floor_db)
        return level

    def update_echo(self, level: float) -> None:
        """Learn the echo floor while the speaker is playing."""
        rate = 0.3 if level > self.echo_db else 0.05
        self.echo_db += rate * (level - self.echo_db)

    def reset_echo(self) -> None:
        self.echo_db = -100.0

    @property
    def snr_db(self) -> float:
        return self.level_db - self.floor_db

"""Runtime settings, editable from the admin UI and persisted to JSON.

Each field carries metadata (label, help, min, max, options) so the UI can
render a form without hard-coding it. Reads are plain attribute access, so the
audio hot path pays nothing for this flexibility.
"""
from __future__ import annotations

import copy
import json
import logging
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

log = logging.getLogger("smart_assistant.settings")


def opt(default, label: str, help: str = "", lo=None, hi=None, options=None):
    meta = {"label": label, "help": help, "min": lo, "max": hi, "options": options}
    return field(default=default, metadata=meta)


@dataclass
class WakeSettings:
    active_model: str = opt("", "Active wake model", "Model id; blank uses the profile model")
    threshold: float = opt(0.5, "Detection threshold", "Higher means stricter", 0.05, 0.99)
    speaking_boost: float = opt(0.15, "Extra threshold while speaking", "", 0.0, 0.5)
    trigger_frames: int = opt(2, "Frames needed", "N of the last M frames over threshold", 1, 8)
    trigger_window: int = opt(5, "Frame window", "", 1, 16)
    refractory_s: float = opt(1.5, "Refractory seconds", "", 0.0, 5.0)
    vad_gate: float = opt(0.3, "VAD gate", "Ignore frames below this speech probability", 0.0, 0.95)
    verify: bool = opt(True, "Verify with speech recognition", "Second-stage check of every hit")
    verify_min_score: float = opt(0.7, "Verification score", "Fuzzy match needed", 0.3, 1.0)


@dataclass
class AudioSettings:
    denoiser: str = opt("spectral", "Noise reduction", "", options=["none", "spectral", "rnnoise"])
    denoise_strength: float = opt(1.0, "Noise reduction strength", "", 0.0, 2.0)
    highpass_hz: float = opt(80.0, "High-pass filter (Hz)", "Removes rumble", 0.0, 300.0)
    wake_uses_denoised: bool = opt(False, "Wake word sees denoised audio", "Off matches training")


@dataclass
class ListenSettings:
    speech_threshold: float = opt(0.5, "Speech probability", "", 0.1, 0.95)
    end_silence_ms: int = opt(700, "End of speech silence (ms)", "", 300, 2500)
    extended_silence_ms: int = opt(1400, "Silence after unfinished phrase (ms)", "", 500, 4000)
    no_speech_timeout_s: float = opt(6.0, "Give up if nothing said (s)", "", 2.0, 15.0)
    max_utterance_s: float = opt(15.0, "Longest request (s)", "", 4.0, 40.0)
    follow_up_s: float = opt(6.0, "Follow-up window (s)", "Speak without the wake word", 0.0, 20.0)
    preroll_ms: int = opt(400, "Pre-roll (ms)", "Audio kept before speech starts", 100, 1500)


@dataclass
class BargeInSettings:
    enabled: bool = opt(True, "Allow interrupting by voice")
    min_speech_ms: int = opt(350, "Speech needed to interrupt (ms)", "", 150, 1500)
    vad_threshold: float = opt(0.7, "Speech probability while speaking", "", 0.3, 0.98)
    echo_margin_db: float = opt(6.0, "Louder than echo by (dB)", "", 0.0, 20.0)
    duck_level: float = opt(0.3, "Duck volume to", "", 0.0, 1.0)
    merge_window_s: float = opt(3.0, "Merge window while thinking (s)", "", 0.0, 10.0)


@dataclass
class ReplySettings:
    max_words: int = opt(45, "Max words per answer", "", 10, 200)
    temperature: float = opt(0.3, "Creativity", "", 0.0, 1.2)
    num_predict: int = opt(120, "Token limit", "", 32, 512)
    tone: str = opt("", "Extra tone instruction", "e.g. warm and upbeat")
    top_k_chunks: int = opt(3, "Knowledge chunks per answer", "", 1, 8)


@dataclass
class DeviceSettings:
    volume: float = opt(0.8, "Speaker volume", "", 0.0, 1.0)
    session_reset_s: float = opt(120.0, "Forget conversation after (s)", "", 15.0, 1800.0)
    earcons: bool = opt(True, "Play listening chirps")


@dataclass
class Settings:
    wake: WakeSettings = field(default_factory=WakeSettings)
    audio: AudioSettings = field(default_factory=AudioSettings)
    listen: ListenSettings = field(default_factory=ListenSettings)
    barge_in: BargeInSettings = field(default_factory=BargeInSettings)
    reply: ReplySettings = field(default_factory=ReplySettings)
    device: DeviceSettings = field(default_factory=DeviceSettings)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def describe() -> list[dict[str, Any]]:
    """Field metadata for every group, used by the UI to build its form."""
    out = []
    for group in fields(Settings):
        items = []
        for f in fields(group.default_factory()):  # type: ignore[misc]
            kind = type(f.default).__name__
            items.append({"key": f.name, "type": kind, **f.metadata})
        out.append({"group": group.name, "fields": items})
    return out


def _coerce(current: Any, value: Any) -> Any:
    if isinstance(current, bool):
        if not isinstance(value, bool):
            raise ValueError("expected true or false")
        return value
    if isinstance(current, int):
        return int(value)
    if isinstance(current, float):
        return float(value)
    return str(value)


class SettingsStore:
    """Thread-safe owner of the live Settings object and its JSON file."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.current = Settings()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            self._apply(self.current, json.loads(self.path.read_text("utf-8")), strict=False)
        except Exception as exc:  # noqa: BLE001
            log.warning("settings.json unreadable (%s); using defaults", exc)

    @staticmethod
    def _apply(target: Settings, patch: dict[str, Any], strict: bool) -> None:
        for group_name, values in patch.items():
            group = getattr(target, group_name, None)
            if group is None or not isinstance(values, dict):
                if strict:
                    raise ValueError(f"unknown settings group {group_name!r}")
                continue
            metas = {f.name: f.metadata for f in fields(group)}
            for key, value in values.items():
                if key not in metas:
                    if strict:
                        raise ValueError(f"unknown setting {group_name}.{key}")
                    continue
                try:
                    coerced = _coerce(getattr(group, key), value)
                    meta = metas[key]
                    _check(group_name, key, coerced, meta)
                except ValueError:
                    if strict:
                        raise
                    continue
                setattr(group, key, coerced)

    def update(self, patch: dict[str, Any]) -> Settings:
        """Validate a partial update on a copy, then apply it and persist."""
        with self._lock:
            self._apply(copy.deepcopy(self.current), patch, strict=True)
            self._apply(self.current, patch, strict=True)
            self.save()
        return self.current

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.current.to_dict(), indent=2), "utf-8")
        tmp.replace(self.path)


def _check(group_name: str, key: str, value: Any, meta: dict) -> None:
    name = f"{group_name}.{key}"
    if meta.get("min") is not None and value < meta["min"]:
        raise ValueError(f"{name} must be >= {meta['min']}")
    if meta.get("max") is not None and value > meta["max"]:
        raise ValueError(f"{name} must be <= {meta['max']}")
    if meta.get("options") and value not in meta["options"]:
        raise ValueError(f"{name} must be one of {meta['options']}")

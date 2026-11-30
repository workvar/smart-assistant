"""Catalogue of wake word models the server can run.

Sources:
  * trained: produced by the admin UI trainer, stored in data/wake_models/<id>/
  * profile: the model file named in the personalization profile
  * builtin: openWakeWord's stock models (hey_jarvis, alexa, ...)
"""
from __future__ import annotations

import json
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Optional

BUILTINS = ("hey_jarvis", "alexa", "hey_mycroft")


@dataclass
class WakeModelInfo:
    id: str
    name: str
    source: str  # trained | profile | builtin
    path: str  # file path, or openWakeWord builtin name
    phrases: list[str] = field(default_factory=list)
    created_at: float = 0.0
    metrics: dict = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return self.source == "builtin" or Path(self.path).exists()


class WakeModelRegistry:
    def __init__(self, root: Path, profile_paths: Iterable[Path], profile_phrases: list[str]):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._profile_paths = list(profile_paths)
        self._phrases = profile_phrases
        self.version = 0  # bumped when the active model may have changed

    def list(self) -> list[WakeModelInfo]:
        items = [self._read(d) for d in sorted(self.root.iterdir()) if (d / "meta.json").exists()]
        out = [i for i in items if i is not None]
        out.sort(key=lambda i: -i.created_at)
        profile = next((p for p in self._profile_paths if p.exists()), None)
        if profile is not None:
            out.append(WakeModelInfo("profile", profile.stem, "profile", str(profile),
                                     self._phrases, profile.stat().st_mtime))
        out += [WakeModelInfo(f"builtin:{b}", b, "builtin", b, [b.replace("_", " ")])
                for b in BUILTINS]
        return out

    def get(self, model_id: str) -> Optional[WakeModelInfo]:
        return next((m for m in self.list() if m.id == model_id), None)

    def resolve(self, active_id: str) -> Optional[WakeModelInfo]:
        """The model to run: the active id, else newest trained, else profile."""
        if active_id:
            found = self.get(active_id)
            if found is not None and found.available:
                return found
        for info in self.list():
            if info.source in ("trained", "profile") and info.available:
                return info
        return None

    def add(self, onnx_file: Path, name: str, phrases: list[str], metrics: dict) -> WakeModelInfo:
        model_id = time.strftime("%Y%m%d-%H%M%S")
        folder = self.root / model_id
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{_slug(name)}.onnx"
        shutil.copyfile(onnx_file, target)
        info = WakeModelInfo(model_id, name, "trained", str(target), phrases, time.time(), metrics)
        (folder / "meta.json").write_text(json.dumps(asdict(info), indent=2), "utf-8")
        self.version += 1
        return info

    def delete(self, model_id: str) -> bool:
        folder = self.root / model_id
        if not (folder / "meta.json").exists():
            return False
        shutil.rmtree(folder)
        self.version += 1
        return True

    @staticmethod
    def _read(folder: Path) -> Optional[WakeModelInfo]:
        try:
            data = json.loads((folder / "meta.json").read_text("utf-8"))
            return WakeModelInfo(**data)
        except Exception:  # noqa: BLE001
            return None


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in text.lower()).strip("_") or "wake"

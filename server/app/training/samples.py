"""Storage for wake word training samples (WAV files plus a JSON index)."""
from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

from ..audio.pcm import decode_audio_file, to_wav_bytes

KINDS = ("positive", "negative", "background")
SOURCES = ("device", "browser", "upload")


@dataclass
class Sample:
    id: str
    kind: str
    source: str
    file: str
    accepted: bool
    duration_s: float
    created_at: float
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    transcript: str = ""
    label: str = ""


class SampleStore:
    def __init__(self, root: Path):
        self.root = root
        for kind in KINDS:
            (root / kind).mkdir(parents=True, exist_ok=True)
        self._index_path = root / "index.json"
        self._lock = threading.Lock()
        self._items: dict[str, Sample] = self._load()

    def _load(self) -> dict[str, Sample]:
        if not self._index_path.exists():
            return {}
        try:
            raw = json.loads(self._index_path.read_text("utf-8"))
            return {d["id"]: Sample(**d) for d in raw}
        except Exception:  # noqa: BLE001
            return {}

    def _save(self) -> None:
        tmp = self._index_path.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(s) for s in self._items.values()], indent=1), "utf-8")
        tmp.replace(self._index_path)

    def add(self, pcm: np.ndarray, kind: str, source: str, report, label: str = "") -> Sample:
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        sample_id = uuid.uuid4().hex[:12]
        path = self.root / kind / f"{sample_id}.wav"
        path.write_bytes(to_wav_bytes(pcm))
        sample = Sample(sample_id, kind, source, str(path.relative_to(self.root)), report.accepted,
                        round(len(pcm) / 16000, 2), time.time(), report.reasons, report.warnings,
                        report.metrics, report.transcript, label)
        with self._lock:
            self._items[sample_id] = sample
            self._save()
        return sample

    def list(self, kind: Optional[str] = None) -> list[Sample]:
        items = [s for s in self._items.values() if kind is None or s.kind == kind]
        return sorted(items, key=lambda s: -s.created_at)

    def get(self, sample_id: str) -> Optional[Sample]:
        return self._items.get(sample_id)

    def audio(self, sample_id: str) -> np.ndarray:
        sample = self._items[sample_id]
        return decode_audio_file((self.root / sample.file).read_bytes())

    def wav_bytes(self, sample_id: str) -> bytes:
        return (self.root / self._items[sample_id].file).read_bytes()

    def delete(self, sample_id: str) -> bool:
        with self._lock:
            sample = self._items.pop(sample_id, None)
            if sample is None:
                return False
            (self.root / sample.file).unlink(missing_ok=True)
            self._save()
            return True

    def set_accepted(self, sample_id: str, accepted: bool) -> Sample:
        """Manual override when the automatic check is wrong."""
        with self._lock:
            sample = self._items[sample_id]
            sample.accepted = accepted
            self._save()
            return sample

    def accepted_audio(self, kind: str) -> list[np.ndarray]:
        return [self.audio(s.id) for s in self.list(kind) if s.accepted]

    def counts(self) -> dict[str, dict[str, int]]:
        out = {k: {"total": 0, "accepted": 0} for k in KINDS}
        for s in self._items.values():
            out[s.kind]["total"] += 1
            out[s.kind]["accepted"] += int(s.accepted)
        return out

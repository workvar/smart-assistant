"""Speech recognition service (faster-whisper), shared by all devices."""
from __future__ import annotations

import asyncio
import logging
import re
import threading
from dataclasses import dataclass
from typing import Optional

import numpy as np

from ..audio.pcm import int16_to_float
from ..config import AsrConfig

log = logging.getLogger("smart_assistant.asr")

# Whisper invents these on noise or silence. Dropped unless the audio is clearly speech.
_HALLUCINATIONS = {
    "thank you", "thanks for watching", "thank you for watching", "you", "bye",
    "subtitles by the amara org community", "please subscribe",
}


@dataclass(frozen=True)
class AsrResult:
    text: str
    language: str = "en"
    no_speech_prob: float = 0.0
    avg_logprob: float = 0.0

    @property
    def empty(self) -> bool:
        return not self.text.strip()


def _clean_key(text: str) -> str:
    return re.sub(r"[^a-z ]+", "", text.lower()).strip()


class AsrService:
    def __init__(self, cfg: AsrConfig, initial_prompt: str = ""):
        self.cfg = cfg
        self.initial_prompt = initial_prompt or None
        self._model = None
        self._lock = threading.Lock()
        self.error: Optional[str] = None

    @property
    def ready(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        try:
            from faster_whisper import WhisperModel

            log.info("loading Whisper %s (%s)", self.cfg.model_size, self.cfg.device)
            self._model = WhisperModel(self.cfg.model_size, device=self.cfg.device,
                                       compute_type=self.cfg.compute_type)
            self.transcribe(np.zeros(16000, dtype=np.int16))  # warm up
            log.info("Whisper ready")
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            log.error("Whisper failed to load: %s", exc)

    def transcribe(self, pcm: np.ndarray, prompt: Optional[str] = None,
                   language: Optional[str] = None) -> AsrResult:
        if self._model is None:
            raise RuntimeError("speech recognition is not loaded")
        lang = (language or self.cfg.language or "").strip() or None
        with self._lock:
            segments, info = self._model.transcribe(
                int16_to_float(pcm), beam_size=1, language=lang,
                condition_on_previous_text=False, vad_filter=False,
                initial_prompt=(prompt or None) if prompt is not None else self.initial_prompt,
            )
            segs = list(segments)
        text = " ".join(s.text.strip() for s in segs).strip()
        no_speech = max((s.no_speech_prob for s in segs), default=1.0)
        logprob = float(np.mean([s.avg_logprob for s in segs])) if segs else -5.0
        if _clean_key(text) in _HALLUCINATIONS and (no_speech > 0.3 or logprob < -0.8):
            text = ""
        return AsrResult(text, info.language or (lang or "en"), no_speech, logprob)

    async def atranscribe(self, pcm: np.ndarray, prompt: Optional[str] = None,
                          language: Optional[str] = None) -> AsrResult:
        return await asyncio.to_thread(self.transcribe, pcm, prompt, language)

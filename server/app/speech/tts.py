"""Speech synthesis service built on the Kokoro/Piper engines."""
from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from typing import AsyncIterator, Callable

import numpy as np

from ..audio.pcm import resample
from ..config import TtsConfig
from .engines import kokoro_engine, streaming_tts
from .text_cleaner import clean_for_tts

log = logging.getLogger("smart_assistant.tts")


class TtsService:
    sample_rate = streaming_tts.SAMPLE_RATE

    def __init__(self, cfg: TtsConfig, resolve: Callable[[str], object]):
        self.cfg = cfg
        self._resolve = resolve
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        self.error: str | None = None

    @property
    def ready(self) -> bool:
        return streaming_tts.is_available()

    def load(self) -> None:
        r = lambda p: str(self._resolve(p)) if p else ""  # noqa: E731
        streaming_tts.init(
            voice_path_en=r(self.cfg.piper_voice_en),
            voice_path_hi=r(self.cfg.piper_voice_hi),
            kokoro_model=r(self.cfg.kokoro_model),
            kokoro_voices=r(self.cfg.kokoro_voices),
            kokoro_voice_name=self.cfg.kokoro_voice,
        )
        if not self.ready:
            self.error = "no TTS engine available (see server/scripts/setup)"
            log.error(self.error)

    async def stream(self, text: str) -> AsyncIterator[bytes]:
        """Yield int16 PCM chunks at `sample_rate` as they are synthesised."""
        spoken = clean_for_tts(text)
        if not spoken:
            return
        async for chunk in streaming_tts.synthesize_stream_async(spoken):
            yield chunk

    async def render(self, text: str, cache: bool = True) -> bytes:
        """Whole utterance as PCM; short fixed phrases are cached."""
        key = text.strip()
        if cache and key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        parts = [c async for c in self.stream(text)]
        pcm = b"".join(parts)
        if cache and len(key) < 200:
            self._cache[key] = pcm
            while len(self._cache) > 64:
                self._cache.popitem(last=False)
        return pcm

    def voices(self) -> list[str]:
        kokoro = kokoro_engine.get_instance()
        if kokoro is None:
            return []
        try:
            return sorted(kokoro.get_voices())
        except Exception:  # noqa: BLE001
            return []

    def synth_16k(self, text: str, voice: str, speed: float = 1.0) -> np.ndarray:
        """Blocking render with a chosen Kokoro voice, at 16 kHz (for training)."""
        kokoro = kokoro_engine.get_instance()
        if kokoro is None:
            raise RuntimeError("Kokoro is not loaded")
        samples, rate = kokoro.create(text, voice=voice, speed=speed, lang="en-us")
        pcm = (np.clip(np.asarray(samples, np.float32), -1, 1) * 32767).astype(np.int16)
        return resample(pcm, int(rate), 16000)

    async def warm_up(self) -> None:
        if self.ready:
            try:
                await asyncio.wait_for(self.render("Ready.", cache=False), 30)
            except Exception as exc:  # noqa: BLE001
                log.warning("TTS warm-up failed: %s", exc)

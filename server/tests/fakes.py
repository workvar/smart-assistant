"""Test doubles: deterministic ASR, TTS, LLM, VAD and wake model.

Speech is simulated with tones. The *amplitude* of a tone selects what the
fake recogniser "hears", so a test can script a whole conversation as audio.
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator, Optional

import numpy as np

from app.audio.pcm import rms
from app.speech.asr import AsrResult

WAKE_AMP = 9000
SPEECH_AMP = {  # amplitude -> words
    9000: "hello smart assistant",
    5000: "what are the hostel fees",
    6000: "and what about the library",
    7000: "stop",
    4000: "tell me about sports",
}
RATE = 16000


def tone(amp: int, seconds: float, freq: float = 220.0) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.int16)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * RATE), dtype=np.int16)


def words_for(pcm: np.ndarray) -> str:
    if pcm.size == 0:
        return ""
    # Find the loudest sustained tone in the clip.
    frames = pcm[: len(pcm) // 512 * 512].reshape(-1, 512) if len(pcm) >= 512 else pcm.reshape(1, -1)
    levels = [rms(f) * np.sqrt(2) for f in frames]
    heard = []
    for level in levels:
        match = min(SPEECH_AMP, key=lambda a: abs(a - level))
        if abs(match - level) < 500 and (not heard or heard[-1] != SPEECH_AMP[match]):
            heard.append(SPEECH_AMP[match])
    return " ".join(heard)


class FakeAsr:
    ready = True
    error = None

    def __init__(self) -> None:
        self.calls = 0

    def load(self) -> None:
        pass

    def transcribe(self, pcm, prompt=None, language=None) -> AsrResult:
        self.calls += 1
        text = words_for(pcm)
        return AsrResult(text, "en", 0.05 if text else 0.95, -0.2 if text else -2.0)

    async def atranscribe(self, pcm, prompt=None, language=None) -> AsrResult:
        await asyncio.sleep(0.01)
        return self.transcribe(pcm, prompt, language)


class FakeTts:
    sample_rate = 22050
    ready = True
    error = None

    def load(self) -> None:
        pass

    async def warm_up(self) -> None:
        pass

    async def render(self, text: str, cache: bool = True) -> bytes:
        await asyncio.sleep(0)
        # 30 ms of audio per character keeps tests quick but realistic in shape.
        return b"\x01\x00" * int(len(text) * 0.03 * self.sample_rate)

    async def stream(self, text: str) -> AsyncIterator[bytes]:
        yield await self.render(text)

    def voices(self) -> list[str]:
        return []

    def synth_16k(self, text, voice, speed=1.0):
        raise RuntimeError("no voices in tests")


class FakeLlm:
    embeddings_ok: Optional[bool] = False

    def __init__(self, reply: str = "The hostel fee is fifty thousand rupees per year. Rooms are shared."):
        self.reply = reply
        self.requests: list[list[dict]] = []
        self.delay = 0.0

    async def start(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def healthy(self) -> bool:
        return True

    async def warm_up(self) -> None:
        pass

    async def stream_chat(self, messages, options) -> AsyncIterator[str]:
        self.requests.append(messages)
        if self.delay:
            await asyncio.sleep(self.delay)
        for word in self.reply.split(" "):
            await asyncio.sleep(0.002)
            yield word + " "

    async def chat(self, messages, options) -> str:
        return "".join([t async for t in self.stream_chat(messages, options)]).strip()

    async def embed(self, texts):
        return None


class FakeVad:
    """Speech probability from loudness, like a very simple VAD."""

    def __call__(self, frame) -> float:
        return 0.95 if rms(frame) > 1500 else 0.02

    def reset(self) -> None:
        pass


class FakeWakeModel:
    """Scores high while the wake tone is playing."""

    def __init__(self, models) -> None:
        self.models = {"hello_smart_assistant": None}

    def predict(self, block) -> dict:
        level = rms(block) * np.sqrt(2)
        return {"hello_smart_assistant": 0.95 if abs(level - WAKE_AMP) < 500 else 0.01}

    def reset(self) -> None:
        pass

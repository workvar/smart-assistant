"""
Thin-client pipeline: upload a WAV to the Maya server's /ask_audio
endpoint and get back transcript + LLM response + spoken-reply WAV
in one round-trip. Falls back to local Whisper + /query + local TTS
when the server is unreachable.

Keeping this in its own module keeps client.py focused on the I/O
loop. The fallback path lives in client.py because it needs the
existing local transcriber + speaker objects.
"""
from __future__ import annotations

import base64
import logging
from typing import Optional, TypedDict

import requests

log = logging.getLogger("maya-client")


class AudioReply(TypedDict):
    transcript: str
    response: str
    session_id: Optional[str]
    language: str
    audio_bytes: bytes  # WAV; empty when server-side TTS is disabled
    unsupported_language: bool  # server detected a language we don't support
    # Server-side easter-egg short-circuit. When set ('party', 'birthday',
    # 'dj') the server skipped LLM + TTS; the Pi runs the local handler.
    easter_egg: str
    # Server-side quick-reply short-circuit (greetings / small talk).
    # When set, server skipped the LLM; Pi plays its cached WAV.
    quick_reply: str


class RemotePipelineUnavailable(Exception):
    """Server is reachable but /ask_audio errored — caller should fall
    back to the local Whisper path rather than retry."""


class RemotePipeline:
    """One method does the whole STT+LLM+TTS round-trip."""

    def __init__(self, base_url: str, timeout: float = 60.0):
        self.url = f"{base_url.rstrip('/')}/ask_audio"
        self.timeout = timeout

    def ask_audio(
        self, wav_path: str, session_id: Optional[str] = None
    ) -> Optional[AudioReply]:
        """
        Upload `wav_path` and return the parsed reply.

        Returns None when the server is unreachable (connection refused
        or timeout) — caller should fall back to the local pipeline.
        Raises RemotePipelineUnavailable for HTTP-level errors so the
        caller can decide whether to fall back or surface the failure.
        """
        try:
            with open(wav_path, "rb") as f:
                files = {"file": ("query.wav", f, "audio/wav")}
                data = {"session_id": session_id} if session_id else {}
                r = requests.post(
                    self.url, files=files, data=data, timeout=self.timeout
                )
        except (requests.ConnectionError, requests.Timeout) as e:
            log.warning(f"Remote pipeline unreachable: {e}")
            return None

        if r.status_code >= 500:
            raise RemotePipelineUnavailable(
                f"server error {r.status_code}: {r.text[:200]}"
            )
        if r.status_code == 415:
            log.info("Server reported unsupported language for this clip.")
            return AudioReply(
                transcript="", response="", session_id=session_id,
                language="", audio_bytes=b"", unsupported_language=True,
                easter_egg="", quick_reply="",
            )
        r.raise_for_status()

        body = r.json()
        b64 = body.get("audio_b64", "")
        return AudioReply(
            transcript=body.get("transcript", ""),
            response=body.get("response", ""),
            session_id=body.get("session_id"),
            language=body.get("language", ""),
            audio_bytes=base64.b64decode(b64) if b64 else b"",
            unsupported_language=False,
            easter_egg=body.get("easter_egg", ""),
            quick_reply=body.get("quick_reply", ""),
        )

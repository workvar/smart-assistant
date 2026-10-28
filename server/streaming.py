"""
Full-duplex streaming endpoint: /ws/converse

Protocol (text JSON + binary frames):

  Pi → Server
    {"type":"start", "session_id":"..."}        once at the start
    <binary>                                    int16 mono PCM @ 16 kHz
    {"type":"end_of_speech"}                    Pi VAD says user is done
    {"type":"stop"}                             tear down

  Server → Pi
    {"type":"transcript","text":"...","language":"en"}
    {"type":"audio_start","sample_rate":22050}
    <binary>                                    int16 mono PCM @ 22050
    ...
    {"type":"audio_end","response":"..."}       full LLM text for logs
    {"type":"unsupported_language"}             for non-en/hi clips
    {"type":"unclear"}                          empty / silent transcript
    {"type":"error","message":"..."}            anything fatal

The Pi plays each binary chunk as soon as it arrives, so the user
hears Maya start speaking while the LLM is still generating the rest
of the sentence.
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import wave
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

import asr
import easter_eggs
import quick_replies
import streaming_tts
from asr_stream import SpeculativeASR
from text_cleaner import clean_for_tts
from text_corrector import correct as correct_transcript
from timing import TurnTimer

log = logging.getLogger("maya-server")

router = APIRouter()

# Sentence-end punctuation that flushes the LLM token buffer to TTS.
# Hindi danda (।) included so Hinglish replies still chunk naturally.
_SENTENCE_END = re.compile(r"[.!?।\n]")
# Don't synthesise tiny fragments — wait for at least this many chars
# unless the LLM is fully done.
_MIN_FLUSH_CHARS = 12


def _pcm_to_wav_bytes(pcm: bytes, rate: int = 16000) -> bytes:
    """Wrap raw int16 mono PCM as an in-memory WAV blob for asr.transcribe_bytes()."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


@router.websocket("/ws/converse")
async def converse(ws: WebSocket):
    # Imported lazily so a missing httpx in dev doesn't break import-time.
    from server import run_llm_stream  # noqa: WPS433

    await ws.accept()
    log.info("[ws] client connected")

    session_id: Optional[str] = None
    # Owns the audio buffer AND pre-runs Whisper during the user's trailing
    # pause, so `end_of_speech` usually finds the transcript already done.
    speculative = SpeculativeASR(asr.transcribe_bytes, _pcm_to_wav_bytes)

    try:
        while True:
            msg = await ws.receive()

            # Receive can be bytes, text, or a disconnect.
            if msg.get("type") == "websocket.disconnect":
                break

            if (data := msg.get("bytes")) is not None:
                speculative.feed(data)
                speculative.maybe_speculate()
                continue

            if (text := msg.get("text")) is None:
                continue

            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                await ws.send_json({"type": "error", "message": "invalid json"})
                continue

            kind = payload.get("type")
            if kind == "start":
                session_id = payload.get("session_id")
                speculative.reset()
                log.info(f"[ws] start session={session_id}")

            elif kind == "end_of_speech":
                if not asr.is_ready():
                    await ws.send_json({"type": "error", "message": "asr not ready"})
                    continue
                if speculative.is_empty:
                    await ws.send_json({"type": "unclear"})
                    continue

                # Begin per-turn latency instrumentation. Each phase marks
                # its completion; one compact log line is emitted at the
                # end so we can see where time actually goes.
                timer = TurnTimer()

                # Usually resolves instantly: the decode was already run
                # during the user's trailing pause. See asr_stream.py.
                transcript, lang = await speculative.finalize()
                timer.mark("asr_hit" if speculative.hit else "asr")
                speculative.reset()
                if transcript is None:
                    await ws.send_json({"type": "unsupported_language", "language": lang})
                    continue
                if not transcript.strip():
                    await ws.send_json({"type": "unclear", "language": lang})
                    continue

                # Post-process Whisper output for known domain misrecognitions
                # ("Help me out the sports" → "Tell me about the sports", etc.).
                original = transcript
                transcript = correct_transcript(transcript)
                if transcript != original:
                    log.info(f"[corrector] {original!r} → {transcript!r}")

                await ws.send_json(
                    {"type": "transcript", "text": transcript, "language": lang}
                )

                # Easter-egg short-circuit: the Pi has a local handler
                # for these phrases (party.mp3 / birthday.wav / DJ
                # mode), so calling Gemma + TTS would just be wasted
                # work. Tell the Pi which handler to run and skip the
                # rest of this turn.
                egg = easter_eggs.detect(transcript)
                if egg:
                    log.info(
                        f"[ws] easter egg matched ({egg!r}) — skipping LLM/TTS."
                    )
                    await ws.send_json(
                        {"type": "easter_egg", "kind": egg, "text": transcript}
                    )
                    continue

                # Quick-reply short-circuit (greetings / small talk).
                # Pi has the response WAV cached; we just tell it
                # which key fired and skip the LLM/TTS stream.
                qr_key = quick_replies.match(transcript)
                if qr_key:
                    log.info(
                        f"[ws] quick reply matched ({qr_key!r}) — skipping LLM/TTS."
                    )
                    await ws.send_json(
                        {
                            "type": "quick_reply",
                            "key": qr_key,
                            "text": transcript,
                            "response": quick_replies.RESPONSES.get(qr_key, ""),
                        }
                    )
                    continue

                # Stream LLM tokens; flush sentence-by-sentence to Piper.
                await ws.send_json(
                    {"type": "audio_start", "sample_rate": streaming_tts.SAMPLE_RATE}
                )

                full_response = ""
                sentence: list[str] = []
                tts_first_emitted = False

                async def flush(force: bool = False):
                    """Synthesise the buffered sentence and stream PCM out.

                    Uses `synthesize_stream_async` which calls Kokoro's
                    own async `create_stream()` for English — PCM bytes
                    leave the function chunk-by-chunk as the model
                    produces them, so the user hears the start of the
                    reply before the full sentence has been
                    synthesised. Hindi runs Piper in a worker thread.
                    """
                    text_chunk = "".join(sentence)
                    if not text_chunk.strip():
                        sentence.clear()
                        return
                    if not force and len(text_chunk) < _MIN_FLUSH_CHARS:
                        return
                    sentence.clear()
                    # Strip markdown (`**bold**`, `*italic*`, bullets, etc.)
                    # so TTS doesn't pronounce "asterisk asterisk ...".
                    spoken = clean_for_tts(text_chunk)
                    if not spoken:
                        return
                    nonlocal tts_first_emitted
                    async for pcm in streaming_tts.synthesize_stream_async(
                        spoken
                    ):
                        if not tts_first_emitted:
                            timer.mark("tts_first")
                            tts_first_emitted = True
                        await ws.send_bytes(pcm)

                llm_ttft_marked = False
                async for token in run_llm_stream(transcript, session_id):
                    if not llm_ttft_marked:
                        timer.mark("llm_ttft")
                        llm_ttft_marked = True
                    full_response += token
                    sentence.append(token)
                    # Mirror the LLM stream to the Pi for live console
                    # display — Pi prints these inline as they arrive.
                    try:
                        await ws.send_json({"type": "token", "text": token})
                    except Exception:
                        # Don't let console-mirror errors break TTS.
                        log.debug("token mirror send failed", exc_info=True)
                    if _SENTENCE_END.search(token):
                        await flush(force=False)

                timer.mark("llm_total")
                await flush(force=True)
                # Send the cleaned text back too — the Pi logs/displays this.
                await ws.send_json(
                    {"type": "audio_end", "response": clean_for_tts(full_response)}
                )
                timer.emit()

            elif kind == "stop":
                log.info("[ws] client requested stop")
                break

            else:
                await ws.send_json(
                    {"type": "error", "message": f"unknown type {kind!r}"}
                )

    except WebSocketDisconnect:
        log.info("[ws] client disconnected")
    except Exception as e:  # noqa: BLE001
        log.exception(f"[ws] handler error: {e}")
        try:
            await ws.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass
    finally:
        try:
            await ws.close()
        except Exception:
            pass

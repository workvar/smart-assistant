"""
Full-duplex streaming pipeline (Pi side).

Connects to the server's /ws/converse WebSocket and runs:
  1. send `start` JSON,
  2. stream mic chunks as they arrive (no full-clip buffering),
  3. send `end_of_speech` once VAD says the user is done,
  4. receive transcript JSON, then a stream of raw PCM audio chunks
     that are fed straight to a queue-driven PyAudio output, plus a
     final `audio_end` JSON with the full text reply.

Why this matters: the previous /ask_audio path waited until recording
finished before doing anything, then waited again for the LLM, then
again for TTS. The user heard nothing until all three steps had
completed. Here, the server starts speaking the first sentence while
the LLM is still generating the next — same shape as the realtime
APIs from OpenAI/Google/etc.

Falls back gracefully: a `StreamingUnavailable` is raised when the
server doesn't support /ws/converse or the network drops, and the
caller switches to the existing RemotePipeline (/ask_audio) path.
"""
from __future__ import annotations

import json
import logging
import sys
from typing import Optional, TypedDict

import pyaudio

try:
    import websocket  # from `websocket-client`
except ImportError:  # pragma: no cover - dependency check
    websocket = None  # type: ignore[assignment]

from streaming_player import StreamingPlayer

log = logging.getLogger("maya-client")


class StreamingReply(TypedDict):
    transcript: str
    response: str
    language: str
    unsupported_language: bool
    unclear: bool
    # Set by `on_transcript` returning False — tells the caller it
    # already handled the transcript locally (e.g. easter egg) and the
    # WebSocket was closed before the server's audio could arrive.
    aborted: bool
    # Set when the *server* detected an easter-egg phrase and short-
    # circuited its own LLM/TTS pipeline. The caller runs the local
    # handler the same way it would for a client-side abort.
    easter_egg: str
    # Set when the server matched a quick-reply pattern (greetings /
    # small talk). The caller plays the cached WAV locally.
    quick_reply: str


class StreamingUnavailable(Exception):
    """Raised when the streaming endpoint is unreachable or rejects us.
    Caller should drop back to the legacy /ask_audio batch path."""


class StreamingPipeline:
    """One conversation turn over a fresh WebSocket connection.

    Per-turn connections (rather than a long-lived socket) keep the
    server stateless across utterances and make any mid-call failure
    look like a normal connect error to the next turn.
    """

    def __init__(
        self,
        base_url: str,
        pa: pyaudio.PyAudio,
        output_device_index: int = -1,
        connect_timeout: float = 5.0,
    ):
        if websocket is None:
            raise StreamingUnavailable(
                "websocket-client not installed; pip install websocket-client"
            )
        # http(s) → ws(s)
        scheme = "wss" if base_url.startswith("https://") else "ws"
        host = base_url.split("://", 1)[-1].rstrip("/")
        self.url = f"{scheme}://{host}/ws/converse"
        self.pa = pa
        self.output_device_index = output_device_index
        self.connect_timeout = connect_timeout
        # One StreamingPlayer for the lifetime of the pipeline. Its
        # PyAudio output stream is opened on the first turn's
        # `audio_start` and reused — saves 100-200 ms per turn that
        # used to be spent in `pa.open()`. The server-side streaming
        # TTS always emits 22 050 Hz so we can open the stream at that
        # rate without re-negotiating per turn.
        self._player = StreamingPlayer(
            self.pa,
            sample_rate=22050,
            output_device_index=self.output_device_index,
        )

    # ------------------------------------------------------------------ #
    def converse(
        self,
        mic_chunks,
        session_id: Optional[str] = None,
        on_transcript=None,
        on_end_of_speech=None,
        on_audio_start=None,
    ) -> StreamingReply:
        """Run one full duplex turn.

        Args:
          mic_chunks: iterable of int16 mono 16 kHz PCM `bytes` from the
                      mic. Iteration ends when the recorder's VAD says
                      the user is done — at that point we send
                      `end_of_speech` and switch to receive mode.
          session_id: optional session id to keep multi-turn LLM history.
          on_transcript: optional callback fired the moment the server
                      returns the transcript (lets the UI/LED switch
                      from "thinking" to "speaking" before audio plays).
          on_end_of_speech: optional callback fired right after we tell
                      the server the user is done speaking. Use this to
                      kick off a "waiting" cue (e.g. ThinkingSound) that
                      fills the gap before the first audio packet.
          on_audio_start: optional callback fired when the first audio
                      packet arrives (server's `audio_start` JSON).
                      Use this to stop the waiting cue.
        """
        try:
            ws = websocket.create_connection(self.url, timeout=self.connect_timeout)
        except Exception as e:  # noqa: BLE001
            raise StreamingUnavailable(f"connect failed: {e}") from e

        ws.settimeout(60.0)
        # Reuse the pipeline's persistent player; ensure no leftover
        # state from a prior interrupted turn.
        player = self._player
        player_started = False
        result: StreamingReply = {
            "transcript": "",
            "response": "",
            "language": "",
            "unsupported_language": False,
            "unclear": False,
            "aborted": False,
            "easter_egg": "",
            "quick_reply": "",
        }

        # Set once the first PCM frame arrives so `on_audio_start` (which
        # the caller uses to stop the thinking-sound) fires on real audio,
        # not the `audio_start` JSON header that precedes it by 100-300ms.
        first_audio_seen = False
        # Set once we've written the "Maya >" prefix for this turn's
        # live token stream — keeps the inline `sys.stdout.write` clean.
        token_stream_started = False

        try:
            ws.send(json.dumps({"type": "start", "session_id": session_id}))

            # ---- Phase 1: stream mic frames up ----
            for chunk in mic_chunks:
                ws.send_binary(chunk)

            # ---- Phase 2: tell the server we're done & receive ----
            ws.send(json.dumps({"type": "end_of_speech"}))
            log.info("Waiting for response from server...")
            if on_end_of_speech:
                try:
                    on_end_of_speech()
                except Exception:
                    log.debug("on_end_of_speech callback raised", exc_info=True)

            while True:
                opcode, data = ws.recv_data()
                if opcode == websocket.ABNF.OPCODE_TEXT:
                    msg = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
                    t = msg.get("type")
                    if t == "transcript":
                        result["transcript"] = msg.get("text", "")
                        result["language"] = msg.get("language", "")
                        if on_transcript:
                            try:
                                keep_going = on_transcript(result["transcript"])
                            except Exception:
                                log.debug("on_transcript callback raised", exc_info=True)
                                keep_going = True
                            # Returning False means the caller intercepted the
                            # transcript (easter egg, command etc.) and doesn't
                            # want the LLM/TTS payload — close the socket now
                            # so the server stops generating.
                            if keep_going is False:
                                log.info("on_transcript signalled abort — closing WS.")
                                result["aborted"] = True
                                break
                    elif t == "token":
                        # Live token mirror from the server's LLM stream —
                        # write inline so the console shows the response
                        # being typed out word-by-word, like a chat UI.
                        chunk = msg.get("text", "")
                        if chunk:
                            if not token_stream_started:
                                sys.stdout.write("Maya > ")
                                token_stream_started = True
                            sys.stdout.write(chunk)
                            sys.stdout.flush()
                    elif t == "audio_start":
                        rate = int(msg.get("sample_rate", 22050))
                        if rate != player._rate:
                            log.warning(
                                f"[ws] server announced rate {rate} but "
                                f"persistent player is {player._rate} — "
                                "audio may sound off-pitch."
                            )
                        # NOTE: `audio_start` is just the JSON header — the
                        # first PCM packet still hasn't arrived. We start the
                        # output stream now (so feed() is ready) but defer
                        # `on_audio_start` (which kills the thinking-sound)
                        # until the first binary frame lands below.
                        player.start()
                        player_started = True
                    elif t == "audio_end":
                        result["response"] = msg.get("response", "")
                        if player_started:
                            player.end()
                            player.join()
                            player_started = False
                        break
                    elif t == "unsupported_language":
                        result["unsupported_language"] = True
                        break
                    elif t == "unclear":
                        result["unclear"] = True
                        break
                    elif t == "easter_egg":
                        # Server detected a local-handler phrase and
                        # skipped the LLM/TTS — record the kind so the
                        # caller can dispatch.
                        result["easter_egg"] = msg.get("kind", "")
                        if not result["transcript"]:
                            result["transcript"] = msg.get("text", "")
                        break
                    elif t == "quick_reply":
                        # Server matched a greeting / small-talk
                        # pattern and skipped the LLM/TTS. The caller
                        # plays the Pi's cached WAV; we also carry the
                        # server-rendered text as a cache-miss fallback.
                        result["quick_reply"] = msg.get("key", "")
                        if msg.get("response") and not result["response"]:
                            result["response"] = msg.get("response", "")
                        if not result["transcript"]:
                            result["transcript"] = msg.get("text", "")
                        break
                    elif t == "error":
                        raise StreamingUnavailable(
                            f"server error: {msg.get('message')}"
                        )
                    else:
                        log.warning(f"[ws] unknown message type: {t}")

                elif opcode == websocket.ABNF.OPCODE_BINARY:
                    if player_started:
                        if not first_audio_seen:
                            first_audio_seen = True
                            log.info("Streaming server response...")
                            if on_audio_start:
                                try:
                                    on_audio_start()
                                except Exception:
                                    log.debug(
                                        "on_audio_start callback raised",
                                        exc_info=True,
                                    )
                        player.feed(data)
                    else:
                        log.warning("[ws] received audio before audio_start")

                elif opcode in (
                    websocket.ABNF.OPCODE_CLOSE,
                    websocket.ABNF.OPCODE_PING,
                    websocket.ABNF.OPCODE_PONG,
                ):
                    if opcode == websocket.ABNF.OPCODE_CLOSE:
                        break

        except StreamingUnavailable:
            if player_started:
                player.stop()
                player.join(timeout=2.0)
            raise
        except Exception as e:  # noqa: BLE001
            if player_started:
                player.stop()
                player.join(timeout=2.0)
            raise StreamingUnavailable(f"ws turn failed: {e}") from e
        finally:
            # Always close the inline token stream with a newline on any
            # exit path so the next log line doesn't append to "Maya > ...".
            if token_stream_started:
                sys.stdout.write("\n")
                sys.stdout.flush()
            try:
                ws.close()
            except Exception:
                pass

        return result

    def shutdown(self) -> None:
        """Release the persistent output stream. Call once at app exit."""
        try:
            self._player.shutdown()
        except Exception:
            pass

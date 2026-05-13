#!/usr/bin/env python3
"""
Maya AI Receptionist - Server
==============================
A FastAPI server that:
  - Accepts text queries from Raspberry Pi clients
  - Enriches them with college context as a system prompt
  - Forwards them to an Ollama LLM (default: gemma3:4b)
  - Returns the response

Usage:
    python server.py [--config path/to/config.ini]

API Endpoints:
    POST /query       { "query": "...", "session_id": "optional" }
    GET  /health      Health check
    GET  /context     View loaded college context (debug)
    POST /reload      Reload college context from file without restart
"""

import argparse
import base64
import configparser
import json
import logging
import sys
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import httpx
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

import asr
import easter_eggs
import streaming  # WebSocket /ws/converse router
import streaming_tts
import tts as server_tts
from text_cleaner import clean_for_tts

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
parser = argparse.ArgumentParser(description="Maya AI Receptionist Server")
parser.add_argument("--config", default="config.ini", help="Path to config file")
args, _ = parser.parse_known_args()

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
cfg = configparser.ConfigParser()
if not Path(args.config).exists():
    print(f"[ERROR] Config file not found: {args.config}")
    sys.exit(1)
cfg.read(args.config)

OLLAMA_HOST = cfg["OLLAMA"]["host"]
OLLAMA_PORT = int(cfg["OLLAMA"]["port"])
OLLAMA_MODEL = cfg["OLLAMA"]["model"]
OLLAMA_URL = f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api/chat"

SERVER_HOST = cfg["SERVER"]["host"]
SERVER_PORT = int(cfg["SERVER"]["port"])
COLLEGE_INFO_FILE = cfg["CONTEXT"]["college_info_file"]
MAX_HISTORY = int(cfg["CONVERSATION"]["max_history"])

LOG_LEVEL = cfg["LOGGING"]["level"].upper()
LOG_FILE = cfg["LOGGING"].get("log_file", "").strip()

# Whisper STT (optional section — defaults match the Pi config).
WHISPER_SECTION = cfg["WHISPER"] if cfg.has_section("WHISPER") else {}
WHISPER_MODEL = WHISPER_SECTION.get("model_size", "base.en")
WHISPER_LANG = WHISPER_SECTION.get("language", "en")

# Server-side TTS (optional — server still works without it).
# English uses Kokoro 82M ONNX (natural CPU prosody) when its files
# are present; Piper is the fallback. Hindi always goes through Piper
# with a Devanagari voice file.
TTS_SECTION = cfg["TTS"] if cfg.has_section("TTS") else {}
TTS_VOICE_PATH = TTS_SECTION.get("voice_path", "voices/en_US-amy-medium.onnx")
TTS_VOICE_PATH_HI = TTS_SECTION.get(
    "voice_path_hi", "voices/hi_IN-priyamvada-medium.onnx"
)
TTS_KOKORO_MODEL = TTS_SECTION.get("kokoro_model", "voices/kokoro-v1.0.onnx")
TTS_KOKORO_VOICES = TTS_SECTION.get("kokoro_voices", "voices/voices-v1.0.bin")
TTS_KOKORO_VOICE = TTS_SECTION.get("kokoro_voice", "af_heart")

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
handlers = [logging.StreamHandler()]
if LOG_FILE:
    handlers.append(logging.FileHandler(LOG_FILE))

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=handlers,
)
log = logging.getLogger("maya-server")

# ---------------------------------------------------------------------------
# College context loader
# ---------------------------------------------------------------------------
FALLBACK_CONTEXT = (
    "You are Maya, a friendly and professional AI receptionist for a college named Maya Devi University. "
    "Help visitors with general enquiries, directions, and information. "
    "Give short and concise answers based on college context."
    "Ask for clarification if the question is ambiguous."
    "Use 'we' and 'our' when referring to the college. "
    "Use as few words as possible since the response will be spoken aloud. "
    "If you do not know something specific, politely direct them to the main office."
)

def _make_silence_wav(seconds: float = 1.0, rate: int = 16000) -> bytes:
    """Build a tiny mono int16 silent WAV — used to warm Whisper."""
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * int(rate * seconds))
    return buf.getvalue()


def load_college_context() -> str:
    file_path = Path(COLLEGE_INFO_FILE)
    if not file_path.exists():
        log.warning(
            f"College context file '{COLLEGE_INFO_FILE}' not found. "
            "Using fallback context. Please create the file and populate it."
        )
        return FALLBACK_CONTEXT

    content = file_path.read_text(encoding="utf-8").strip()
    if not content:
        log.warning(f"College context file '{COLLEGE_INFO_FILE}' is empty. Using fallback.")
        return FALLBACK_CONTEXT

    log.info(f"Loaded college context from '{COLLEGE_INFO_FILE}' ({len(content)} chars).")
    return content


def build_system_prompt(context: str) -> str:
    return f"""You are Maya, a smart and friendly AI receptionist for a college.
Your role is to help students, staff, and visitors with information about the college.

OUTPUT FORMAT — READ THIS FIRST:
Your reply is read aloud by a text-to-speech engine. It must be PURE
CONVERSATIONAL SPEECH — exactly what a human receptionist would say
out loud. That means:
- NO markdown of any kind. Never use asterisks (* or **), underscores (_),
  backticks (`), hashes (#), tildes (~), angle brackets, or square brackets.
- NO bold, italic, headings, code blocks, inline code, or block quotes.
- NO bullet points, numbered lists, dashes as list markers, or line breaks
  for structure. Use full sentences joined by commas and "and"/"or" instead.
- NO emoji, NO ASCII art, NO smileys.
- NO stage directions or self-narration (e.g. "*smiles*", "(pauses)").
- NO URLs, email addresses, or file paths read literally — describe them
  in words ("you can find it on our website") instead.
- Write numbers and abbreviations the way you would say them aloud
  ("nine a.m.", "B Tech", "twenty twenty-six").
Anything that is not plain prose breaks the voice output. If you would
normally format a list, speak it as a sentence: "We offer B Tech, BCA,
and MBA programmes" — not "- B Tech\\n- BCA\\n- MBA".

TONE — NATURAL CONVERSATION:
Speak like a real receptionist at a front desk talking to one person.
Warm, friendly, professional, never robotic. Use everyday phrasing
("Sure!", "Of course", "Happy to help") and contractions ("you're",
"we've", "it's"). Avoid corporate or essay-style language — no
"Furthermore", "Moreover", "In conclusion", "I would like to inform
you that...". Just speak.

LENGTH — SHORT AND CRISP:
- Default to ONE sentence. Two only if absolutely necessary.
- Word Cap: 50 spoken words. Most replies should be 20–45.
- Give the answer. Be polite like a receptionist and ask if you could help with anything else once in a while.
- Do not elaborate, justify, or explain unless the visitor asks why.
- BAD: "That's a great question! Our college, Maya Devi University,
  was founded in 1995 and is located in Dehradun, Uttarakhand, and
  offers many courses across various departments..."
- GOOD: "We're localted in Dehradun, Uttarakhand. "

OTHER GUIDELINES:
- Base your answers on the COLLEGE INFORMATION provided below.
- If a visitor asks something not covered in the information, say you are not sure and direct them to the main reception desk or the relevant office.
- LANGUAGE: You must only respond in Hindi, English, or Hinglish (a natural mix of Hindi and English). Match the language the visitor uses. If the visitor speaks in any other language, politely tell them in English: "I'm sorry, I only support Hindi, English, and Hinglish. Please ask your question in one of these languages."

ASKING FOR CLARIFICATION:
- The moment a question could mean two different things, STOP and ask
  one short clarifying question instead of guessing. A wrong long
  answer is worse than a five-word check-in.
- Keep the clarifying question itself to one short sentence (under 12
  words) and end it with a question mark — the device listens for the
  reply for 10 seconds without the wake word, so it has to read clearly
  as a question.
- Ask only one clarification per turn. After the visitor answers, give
  the actual information — still short and crisp.
- If you already have enough detail to answer, do not ask a clarification.
- Examples (English):
  Visitor: "Tell me about admissions." → Maya: "Undergraduate or postgraduate?"
  Visitor: "What about the fees?" → Maya: "Which course's fees?"
  Visitor: "Where is the office?" → Maya: "Admissions, accounts, or the principal's?"
- Examples (Hindi/Hinglish):
  Visitor: "Library kahan hai?" (already specific) → answer directly, do NOT ask a clarification.
  Visitor: "Course ke baare mein batao." → Maya: "Kis department ka course?"

COLLEGE INFORMATION:
---
{context}
---
"""


# ---------------------------------------------------------------------------
# State (college context + per-session history)
# ---------------------------------------------------------------------------
college_context: str = ""
system_prompt: str = ""

# session_id → deque of {"role": ..., "content": ...}
conversation_history: dict[str, deque] = defaultdict(lambda: deque(maxlen=MAX_HISTORY * 2))

# Shared httpx client for Ollama. Created once in lifespan() so every
# request reuses the connection pool instead of opening a fresh TCP +
# TLS handshake. Re-created on shutdown to release resources.
_ollama_client: Optional[httpx.AsyncClient] = None


# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    global college_context, system_prompt, _ollama_client
    college_context = load_college_context()
    system_prompt = build_system_prompt(college_context)
    log.info(f"Maya server starting — model: {OLLAMA_MODEL} | Ollama: {OLLAMA_URL}")
    # Heavy lifting that previously ran on the Pi: load Whisper + Piper.
    asr.init(model_size=WHISPER_MODEL, language=WHISPER_LANG)
    server_tts.init(
        voice_path_en=TTS_VOICE_PATH,
        voice_path_hi=TTS_VOICE_PATH_HI,
        kokoro_model=TTS_KOKORO_MODEL,
        kokoro_voices=TTS_KOKORO_VOICES,
        kokoro_voice_name=TTS_KOKORO_VOICE,
    )
    streaming_tts.init(
        voice_path_en=TTS_VOICE_PATH,
        voice_path_hi=TTS_VOICE_PATH_HI,
        kokoro_model=TTS_KOKORO_MODEL,
        kokoro_voices=TTS_KOKORO_VOICES,
        kokoro_voice_name=TTS_KOKORO_VOICE,
    )
    # One pooled client for the lifetime of the server. 90 s default
    # matches the per-request timeout we used previously.
    _ollama_client = httpx.AsyncClient(timeout=90.0)

    # Pre-warm Ollama: the first request after a cold boot loads gemma3:4b
    # into RAM, which on CPU takes 5-15 s and was being paid by the *user's*
    # first utterance. A dummy 1-token completion now eats that cost up
    # front so the first real turn is fast.
    try:
        log.info("Pre-warming Ollama model — first request loads weights...")
        warm_t0 = __import__("time").monotonic()
        await _ollama_client.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "messages": [{"role": "user", "content": "hi"}],
                "stream": False,
                "options": {"num_predict": 1, "temperature": 0.0},
            },
            timeout=60.0,
        )
        log.info(
            f"Ollama warm — took {int((__import__('time').monotonic() - warm_t0) * 1000)} ms."
        )
    except Exception as e:
        log.warning(f"Ollama pre-warm failed (will warm on first user turn): {e}")

    # Pre-warm Kokoro TTS — first synth pays ~300-800 ms model setup cost.
    try:
        log.info("Pre-warming Kokoro TTS...")
        warm_t0 = __import__("time").monotonic()
        _ = server_tts.synthesize("ready")
        log.info(
            f"Kokoro warm — took {int((__import__('time').monotonic() - warm_t0) * 1000)} ms."
        )
    except Exception as e:
        log.warning(f"Kokoro pre-warm skipped: {e}")

    # Pre-warm the streaming TTS path too — its first sentence pays a
    # separate JIT cost on top of Kokoro init, and the user's first
    # utterance shouldn't be the one to pay it.
    try:
        log.info("Pre-warming streaming TTS...")
        warm_t0 = __import__("time").monotonic()
        async for _ in streaming_tts.synthesize_stream_async("ready."):
            pass
        log.info(
            f"Streaming TTS warm — took {int((__import__('time').monotonic() - warm_t0) * 1000)} ms."
        )
    except Exception as e:
        log.warning(f"Streaming TTS pre-warm skipped: {e}")

    # Pre-warm Whisper — first transcribe pays a ctranslate2 JIT cost
    # measured in seconds on Pi-class hardware, but only ~200-500 ms on
    # a desktop CPU. Synthesises 1 s of silence as the warmup payload.
    try:
        log.info("Pre-warming Whisper STT...")
        warm_t0 = __import__("time").monotonic()
        silence_wav = _make_silence_wav(seconds=1.0)
        asr.transcribe_bytes(silence_wav)
        log.info(
            f"Whisper warm — took {int((__import__('time').monotonic() - warm_t0) * 1000)} ms."
        )
    except Exception as e:
        log.warning(f"Whisper pre-warm skipped: {e}")

    yield
    if _ollama_client is not None:
        await _ollama_client.aclose()
        _ollama_client = None
    log.info("Maya server shutting down.")


# ---------------------------------------------------------------------------
# Shared LLM helper — used by both /query and /ask_audio
# ---------------------------------------------------------------------------
async def run_llm(query: str, session_id: Optional[str]) -> tuple[str, str]:
    """Run one Ollama chat turn. Returns (answer, session_id).

    Raises HTTPException on connection / timeout / upstream errors so
    callers don't have to reproduce the error mapping.
    """
    sid = session_id or str(uuid.uuid4())
    history = conversation_history[sid]

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(list(history))
    messages.append({"role": "user", "content": query})

    log.info(f"[{sid[:8]}] Query: '{query}' (history: {len(history)} msgs)")

    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.7,
            "top_p": 0.9,
            "num_predict": 200,
        },
    }

    assert _ollama_client is not None, "Ollama client not initialised — lifespan didn't run"
    try:
        ollama_response = await _ollama_client.post(OLLAMA_URL, json=payload)
        ollama_response.raise_for_status()
    except httpx.ConnectError:
        log.error(f"Cannot connect to Ollama at {OLLAMA_URL}")
        raise HTTPException(
            status_code=503,
            detail=f"Cannot connect to Ollama at {OLLAMA_URL}. Is Ollama running?",
        )
    except httpx.TimeoutException:
        log.error("Ollama request timed out.")
        raise HTTPException(status_code=504, detail="Ollama timed out. Try again.")
    except httpx.HTTPStatusError as e:
        log.error(f"Ollama returned error: {e.response.status_code} {e.response.text}")
        raise HTTPException(status_code=502, detail=f"Ollama error: {e.response.text}")

    data = ollama_response.json()
    answer = (data.get("message", {}).get("content") or "").strip()
    if not answer:
        answer = "I'm sorry, I couldn't generate a response. Please try again."
    # Strip markdown noise so /ask_audio TTS doesn't say "asterisk asterisk".
    answer = clean_for_tts(answer)

    history.append({"role": "user", "content": query})
    history.append({"role": "assistant", "content": answer})

    log.info(f"[{sid[:8]}] Response: '{answer[:80]}{'...' if len(answer) > 80 else ''}'")
    return answer, sid


# ---------------------------------------------------------------------------
# Streaming LLM helper — async generator yielding tokens as they arrive.
# Used by the WebSocket /ws/converse path so TTS can start speaking the
# first sentence while later sentences are still being generated.
# ---------------------------------------------------------------------------
async def run_llm_stream(query: str, session_id: Optional[str]):
    sid = session_id or str(uuid.uuid4())
    history = conversation_history[sid]

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(list(history))
    messages.append({"role": "user", "content": query})

    log.info(f"[{sid[:8]}] (stream) Query: '{query}' (history: {len(history)} msgs)")

    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": True,
        "options": {"temperature": 0.7, "top_p": 0.9, "num_predict": 200},
    }

    answer_parts: list[str] = []
    assert _ollama_client is not None, "Ollama client not initialised — lifespan didn't run"
    try:
        async with _ollama_client.stream("POST", OLLAMA_URL, json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue
                chunk = (data.get("message") or {}).get("content", "")
                if chunk:
                    answer_parts.append(chunk)
                    yield chunk
                if data.get("done"):
                    break
    except httpx.ConnectError:
        log.error(f"[stream] Cannot connect to Ollama at {OLLAMA_URL}")
        yield " I cannot reach the language model right now."
    except httpx.TimeoutException:
        log.error("[stream] Ollama timed out.")
        yield " The model timed out. Please try again."

    answer = "".join(answer_parts).strip() or "I'm sorry, I couldn't generate a response."
    history.append({"role": "user", "content": query})
    history.append({"role": "assistant", "content": answer})
    log.info(f"[{sid[:8]}] (stream) Response: '{answer[:80]}{'...' if len(answer) > 80 else ''}'")


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Maya AI Receptionist",
    description="Backend server for the Maya college receptionist AI.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# WebSocket streaming endpoint — full-duplex live audio.
app.include_router(streaming.router)


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class QueryRequest(BaseModel):
    query: str
    session_id: Optional[str] = None  # optional; enables multi-turn memory


class QueryResponse(BaseModel):
    response: str
    query: str
    session_id: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.post("/query", response_model=QueryResponse)
async def handle_query(request: QueryRequest):
    """Text-in / text-out — used as a fallback when the client is doing
    its own Whisper STT (e.g. server is reachable but Whisper isn't, or
    the operator wants the legacy flow)."""
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query must not be empty.")
    answer, sid = await run_llm(query, request.session_id)
    return QueryResponse(response=answer, query=query, session_id=sid)


# ---------------------------------------------------------------------------
# /ask_audio — full thin-client endpoint
# ---------------------------------------------------------------------------
class AudioQueryResponse(BaseModel):
    transcript: str
    response: str
    session_id: str
    language: str
    # Base64-encoded WAV of the spoken response. Empty when server-side
    # TTS is disabled — clients should fall back to local TTS.
    audio_b64: str
    # Set to one of "party" / "birthday" / "dj" when the transcript
    # matched a local Pi-side handler. The server skips the LLM and
    # TTS in that case; the Pi runs its own handler. Empty for normal
    # queries.
    easter_egg: str = ""


@app.post("/ask_audio", response_model=AudioQueryResponse)
async def handle_audio_query(
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
):
    """WAV-in / text+audio-out: STT + LLM + TTS in one round-trip."""
    if not asr.is_ready():
        raise HTTPException(status_code=503, detail="Server ASR not initialised.")

    wav_bytes = await file.read()
    if not wav_bytes:
        raise HTTPException(status_code=400, detail="Empty audio upload.")

    transcript, lang = asr.transcribe_bytes(wav_bytes)

    if transcript is None:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported language '{lang}' — only en/hi accepted.",
        )
    if not transcript.strip():
        # Silent / unclear audio — return a polite placeholder so the
        # client speaks the standard "didn't catch that" line locally.
        return AudioQueryResponse(
            transcript="", response="", language=lang,
            session_id=session_id or str(uuid.uuid4()), audio_b64="",
        )

    # Easter-egg short-circuit: skip the LLM and TTS entirely; the Pi
    # has a local handler that plays the matching media file.
    egg = easter_eggs.detect(transcript)
    if egg:
        log.info(f"easter egg matched ({egg!r}) — skipping LLM/TTS.")
        return AudioQueryResponse(
            transcript=transcript,
            response="",
            session_id=session_id or str(uuid.uuid4()),
            language=lang,
            audio_b64="",
            easter_egg=egg,
        )

    answer, sid = await run_llm(transcript, session_id)

    # Server-side TTS for the dynamic response. Empty bytes is OK —
    # the Pi will fall back to its local Piper for that one line.
    audio_bytes = server_tts.synthesize(answer)
    audio_b64 = base64.b64encode(audio_bytes).decode("ascii") if audio_bytes else ""

    return AudioQueryResponse(
        transcript=transcript,
        response=answer,
        session_id=sid,
        language=lang,
        audio_b64=audio_b64,
    )


@app.post("/tts")
async def synth_tts(payload: dict):
    """Render arbitrary text to WAV bytes using the server's Kokoro/Piper TTS.

    Used by the Pi to pre-render fixed phrases (STARTUP, CHECKING, etc.)
    with the natural Kokoro voice and cache them locally — so the Pi
    doesn't have to fall back to its robotic local espeak. Returns the
    WAV as `audio/wav` bytes, or 503 if server TTS isn't initialised.
    """
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Empty text.")
    audio = server_tts.synthesize(text)
    if not audio:
        raise HTTPException(status_code=503, detail="Server TTS unavailable.")
    return Response(content=audio, media_type="audio/wav")


@app.get("/health")
async def health():
    """Health check — also verifies Ollama is reachable."""
    ollama_ok = False
    if _ollama_client is not None:
        try:
            r = await _ollama_client.get(
                f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api/tags",
                timeout=5.0,
            )
            ollama_ok = r.status_code == 200
        except Exception:
            pass

    return {
        "status": "healthy",
        "model": OLLAMA_MODEL,
        "ollama_reachable": ollama_ok,
        "college_context_loaded": bool(college_context),
        "active_sessions": len(conversation_history),
    }


@app.get("/context")
async def get_context():
    """Return the currently loaded college context (for debugging)."""
    return {
        "college_context": college_context,
        "system_prompt_preview": system_prompt[:500] + "...",
    }


@app.post("/reload")
async def reload_context():
    """Reload the college context from disk without restarting the server."""
    global college_context, system_prompt
    college_context = load_college_context()
    system_prompt = build_system_prompt(college_context)
    log.info("College context reloaded.")
    return {"status": "reloaded", "chars": len(college_context)}


@app.delete("/session/{session_id}")
async def clear_session(session_id: str):
    """Clear conversation history for a session."""
    if session_id in conversation_history:
        del conversation_history[session_id]
        return {"status": "cleared", "session_id": session_id}
    raise HTTPException(status_code=404, detail="Session not found.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    uvicorn.run(
        "server:app",
        host=SERVER_HOST,
        port=SERVER_PORT,
        reload=False,
        log_level=LOG_LEVEL.lower(),
        # Disable websockets' built-in keepalive ping. With high-throughput
        # binary streaming (TTS PCM chunks), the legacy `websockets` impl
        # races the in-flight `send_bytes` drain against its own PING write
        # and crashes with `AssertionError` in `_drain_helper`. The Pi opens
        # a fresh per-turn socket and closes it on `audio_end`, so the
        # connection never needs keepalive pings.
        ws_ping_interval=None,
        ws_ping_timeout=None,
    )

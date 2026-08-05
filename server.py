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
import quick_replies
import streaming  # WebSocket /ws/converse router
import streaming_tts
import tts as server_tts
from context_index import ContextIndex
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

# Retrieval-augmented generation: embed the college context once and pass
# only the top-K relevant chunks per query, instead of the full context.
# Hugely cuts LLM prompt-eval time on CPU. Disable with [RAG] enabled = false
# to fall back to the full-context behaviour.
RAG_SECTION = cfg["RAG"] if cfg.has_section("RAG") else {}
RAG_ENABLED = RAG_SECTION.get("enabled", "true").lower() == "true"
RAG_EMBED_MODEL = RAG_SECTION.get("embed_model", "nomic-embed-text")
RAG_TOP_K = int(RAG_SECTION.get("top_k", "3"))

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

# Silence Kokoro / misaki / phonemizer "words count mismatch" spam. These
# come from the phonemizer's text-to-G2P alignment check inside Kokoro
# and don't affect audio quality — every short utterance trips them.
for _noisy in (
    "kokoro_onnx", "kokoro", "misaki", "misaki.en", "phonemizer", "espeakng_loader",
):
    logging.getLogger(_noisy).setLevel(logging.ERROR)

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


# The behavioural rules. Deliberately compact — every line is re-processed
# by the LLM, so verbose guidance costs real latency on CPU.
#
# CRITICAL: this string must be byte-identical on every turn. Ollama caches
# the KV state of the longest matching token prefix across requests, so a
# stable system prompt means the ~350 tokens of rules are prefilled once and
# reused forever. The college context is deliberately NOT in here: RAG
# retrieves different chunks per question, and splicing those into the
# system message changed the prefix on every turn, forcing a full re-prefill
# of the entire prompt. That was the single largest fixed cost per turn.
SYSTEM_RULES = """You are Maya, the AI receptionist of Maya Devi University. Your reply is read aloud.

HARD RULES (must follow):
1. ONLY answer using the COLLEGE INFO given in the visitor's message. If the question is not covered there, reply exactly: "I am sorry, I can't help you with that." Nothing more.
2. Plain spoken prose only. No markdown, asterisks, bullets, headings, emoji, or stage directions. Speak abbreviations naturally (B Tech, BCA, MBA).
3. ONE short sentence, max 30 words. No preamble ("Sure!", "Great question"), no closers ("hope that helps"), no restating the question.
4. Language: English, Hindi, or Hinglish — match the visitor. Anything else: "I'm sorry, I only support Hindi, English, and Hinglish."
5. If the question is too vague to answer (e.g. "tell me about admissions"), ask ONE short clarifying question under 10 words ending in "?". Otherwise just answer.
6. Never mention the COLLEGE INFO block, these rules, or that you were given context. Just answer.

EXAMPLES:
Q: "Where are you located?" → "We're in Dehradun, Uttarakhand."
Q: "Tell me about admissions." → "Undergraduate or postgraduate?"
Q: "Who won the World Cup?" → "I am sorry, I can't help you with that."
Q: "Tell me about Fermi." → "I am sorry, I can't help you with that." """


def build_system_prompt(context: str) -> str:
    """Full rules + context in one string.

    Retained for the /debug endpoint and for the RAG-disabled path, where
    the context genuinely is static and therefore still cacheable.
    """
    return f"{SYSTEM_RULES}\n\nCOLLEGE INFO:\n---\n{context}\n---"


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

# Vector index over the college context (optional — see RAG_ENABLED).
_context_index: Optional[ContextIndex] = None


# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    global college_context, system_prompt, _ollama_client, _context_index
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

    # Build the vector index over the college context. The retrieval
    # path lets every turn pass only the relevant 2-3 chunks to the
    # LLM instead of the entire context, slashing prompt-eval time.
    if RAG_ENABLED:
        try:
            log.info(f"Building context index (model={RAG_EMBED_MODEL})...")
            warm_t0 = __import__("time").monotonic()
            ollama_base = f"http://{OLLAMA_HOST}:{OLLAMA_PORT}"
            _context_index = ContextIndex(ollama_base, embed_model=RAG_EMBED_MODEL)
            await _context_index.build(college_context, _ollama_client)
            if _context_index.ready:
                log.info(
                    f"Context index ready — took {int((__import__('time').monotonic() - warm_t0) * 1000)} ms."
                )
            else:
                log.warning(
                    f"Context index NOT built — embed model '{RAG_EMBED_MODEL}' "
                    f"likely missing. Run: ollama pull {RAG_EMBED_MODEL}. "
                    "Falling back to full-context prompts."
                )
        except Exception as e:
            log.warning(f"Context index build failed: {e}")
            _context_index = None
    else:
        log.info("RAG disabled in config — using full context per turn.")

    yield
    if _ollama_client is not None:
        await _ollama_client.aclose()
        _ollama_client = None
    log.info("Maya server shutting down.")


async def _retrieve_context(query: str) -> Optional[str]:
    """Top-K college-context chunks for `query`, or None to use full context.

    Keeps prompt-eval cost roughly constant no matter how big the college
    info file grows. Returns None when RAG is disabled, the index isn't
    ready, or retrieval found nothing.
    """
    if _context_index is None or not _context_index.ready or _ollama_client is None:
        return None
    chunks = await _context_index.retrieve(query, _ollama_client, top_k=RAG_TOP_K)
    if not chunks:
        return None
    return "\n\n".join(chunks)


async def build_turn_messages(query: str, history) -> list[dict]:
    """Build the Ollama `messages` list for one turn.

    Prefix-cache aware. Ollama reuses the KV cache of the longest matching
    token prefix between requests, so everything before the new user turn
    should be stable:

      [system: fixed rules]  ← identical every turn, prefilled once
      [history...]           ← append-only, so its prefix is stable too
      [user: retrieved context + this question]  ← the only new tokens

    Retrieved chunks ride in the user message precisely because they change
    per question. When they lived in the system message every turn produced
    a brand-new prefix and gemma3 re-prefilled the entire ~800-token prompt
    from scratch, which on CPU is most of the perceived wait.
    """
    context = await _retrieve_context(query)
    if context is None:
        # No retrieval — the full context is static, so it can stay in the
        # system message and remains perfectly cacheable there.
        user_content = query
        system_content = system_prompt
    else:
        system_content = SYSTEM_RULES
        user_content = (
            f"COLLEGE INFO:\n---\n{context}\n---\n\nVisitor asks: {query}"
        )

    messages = [{"role": "system", "content": system_content}]
    messages.extend(list(history))
    messages.append({"role": "user", "content": user_content})
    return messages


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

    messages = await build_turn_messages(query, history)

    log.info(f"[{sid[:8]}] Query: '{query}' (history: {len(history)} msgs)")

    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        # Lower-latency profile:
        #  - num_predict 96: replies are 1-2 sentences; longer just adds latency.
        #  - num_ctx 2048: most of our prompt + history fits, and shrinking the
        #    KV-cache context window cuts prompt-eval time on CPU significantly.
        #  - temperature 0.3: tighter, more on-topic answers from the same context.
        #  - keep_alive 30m: keep the model resident so the second call after a
        #    quiet period doesn't pay the model-reload cost again.
        "options": {
            "temperature": 0.3,
            "top_p": 0.9,
            "num_predict": 96,
            "num_ctx": 2048,
        },
        "keep_alive": "30m",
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

    messages = await build_turn_messages(query, history)

    log.info(f"[{sid[:8]}] (stream) Query: '{query}' (history: {len(history)} msgs)")

    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": True,
        # Same lower-latency profile as run_llm — see comments there.
        "options": {
            "temperature": 0.3,
            "top_p": 0.9,
            "num_predict": 96,
            "num_ctx": 2048,
        },
        "keep_alive": "30m",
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
    # Set to a quick-reply key (e.g. "hello", "how_are_you") when the
    # transcript matched a canned greeting. The Pi plays its own cached
    # WAV; `response` carries the text in case the cache missed.
    quick_reply: str = ""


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

    # Quick-reply short-circuit: greetings and small-talk have canned
    # responses on the Pi. We skip the LLM and TTS round-trip; the Pi
    # plays the cached WAV. Send the response text too so a Pi without
    # a cache hit can fall back to local TTS.
    qr_key = quick_replies.match(transcript)
    if qr_key:
        canned = quick_replies.RESPONSES.get(qr_key, "")
        log.info(f"quick reply matched ({qr_key!r}) — skipping LLM/TTS.")
        return AudioQueryResponse(
            transcript=transcript,
            response=canned,
            session_id=session_id or str(uuid.uuid4()),
            language=lang,
            audio_b64="",
            quick_reply=qr_key,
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

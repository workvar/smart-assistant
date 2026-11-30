# Millie Alexa-like Device Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a server-orchestrated Millie device: accurate wake guards, short friendly answers, hybrid barge-in, LED states, `/admin` knowledge UI, and a thin Pi client — with DJ/eggs/batch paths removed.

**Architecture:** Persistent `/ws/device` WebSocket; server owns `IDLE|LISTENING|THINKING|SPEAKING|FOLLOW_UP`; Pi only does wake/mic/speaker/LED. Admin UI + `settings.json` + knowledge versions live on the server. Runtime wake silence/VAD gates ship before a trained `hello_millie.onnx`.

**Tech Stack:** FastAPI, WebSockets, Ollama, Whisper, Kokoro/Piper TTS, openWakeWord, PyAudio, NeoPixel SPI (optional), vanilla HTML/JS admin.

**Spec:** `docs/superpowers/specs/2026-08-10-millie-alexa-device-design.md` (also under `server/` and `raspberry-pi/`)

## Global Constraints

- Persona name in all user-facing copy and system prompts: **Millie** (university knowledge stays Maya Devi University)
- Default reply: friendly, expressive, **max ~40 words**, 1–2 sentences; admin can tune
- Follow-up window default: **6 seconds** (`follow_up_seconds`)
- Mid-speech interrupt: **wake word only**; follow-up: speech without wake
- No Pi `/ask_audio` or local Whisper fallback; no DJ/music; no party/birthday eggs
- Admin at `http://<host>:8000/admin` with **no auth** in v1
- LED modes: `idle|listening|thinking|speaking|follow_up|error` (hardware optional stub)
- Two git roots: commit server changes in `server/`, Pi changes in `raspberry-pi/`
- Prefer small focused modules; add `pytest` where missing

## File map

| Path | Responsibility |
|------|----------------|
| `server/settings_store.py` | Load/save `settings.json` personality knobs |
| `server/knowledge_store.py` | Parse/edit `college_context.txt`, version snapshots |
| `server/device_session.py` | Pure state machine + LED mode mapping |
| `server/device_hub.py` | Connected device registry (ws, state, device_id) |
| `server/device_ws.py` | `/ws/device` protocol handler |
| `server/admin_api.py` | `/admin/api/*` JSON routes |
| `server/admin/` | Static admin UI (index.html, app.js, styles.css) |
| `server/server.py` | Wire routers, Millie rules, personality → LLM options |
| `server/streaming.py` | Deprecate/remove `/ws/converse` after device WS lands |
| `raspberry-pi/wake_word.py` | Energy + VAD gate, presets, spike mute |
| `raspberry-pi/led_controller.py` | speaking / follow_up / error; drop party/birthday |
| `raspberry-pi/device_client.py` | Long-lived `/ws/device` client |
| `raspberry-pi/client.py` | Thin main loop only |
| `raspberry-pi/WAKE_WORD.md` | Training + config swap guide |
| Delete | `music_player.py`, `remote_pipeline.py`, `easter_eggs.py` (both), batch paths |

---

### Task 1: Personality settings store + Millie system rules

**Files:**
- Create: `server/settings_store.py`
- Create: `server/tests/test_settings_store.py`
- Modify: `server/server.py` (`SYSTEM_RULES`, `run_llm`, `run_llm_stream`, lifespan)
- Create: `server/settings.json` (defaults)
- Modify: `server/requirements.txt` (add `pytest` if missing)

**Interfaces:**
- Produces:
  - `Settings` dataclass: `friendliness: int` (1–5), `conciseness: int` (1–5), `max_words: int` (default 40), `tone_line: str`, `follow_up_seconds: float` (default 6.0)
  - `load_settings(path: Path | None = None) -> Settings`
  - `save_settings(settings: Settings, path: Path | None = None) -> None`
  - `build_system_rules(settings: Settings) -> str`
  - `llm_options(settings: Settings) -> dict` → includes `num_predict` derived from `max_words`

- [ ] **Step 1: Add pytest dependency and test skeleton**

Add to `server/requirements.txt`:
```
pytest>=8.0.0
```

Create `server/tests/test_settings_store.py`:
```python
from pathlib import Path
import settings_store as ss

def test_defaults_and_roundtrip(tmp_path: Path):
    path = tmp_path / "settings.json"
    s = ss.load_settings(path)
    assert s.max_words == 40
    assert s.follow_up_seconds == 6.0
    s.max_words = 25
    s.tone_line = "Warm campus guide."
    ss.save_settings(s, path)
    s2 = ss.load_settings(path)
    assert s2.max_words == 25
    assert "Warm" in s2.tone_line

def test_system_rules_say_millie_and_max_words():
    s = ss.Settings(friendliness=4, conciseness=4, max_words=40, tone_line="", follow_up_seconds=6.0)
    rules = ss.build_system_rules(s)
    assert "Millie" in rules
    assert "Maya Devi University" in rules
    assert "40" in rules
    assert "The assistant," not in rules  # persona must not be the assistant
```

- [ ] **Step 2: Run test — expect fail**

```bash
cd server && ./venv/bin/pip install pytest -q && ./venv/bin/pytest tests/test_settings_store.py -v
```
Expected: FAIL (module missing)

- [ ] **Step 3: Implement `settings_store.py`**

```python
from __future__ import annotations
from dataclasses import asdict, dataclass
from pathlib import Path
import json

DEFAULT_PATH = Path(__file__).with_name("settings.json")

@dataclass
class Settings:
    friendliness: int = 4
    conciseness: int = 4
    max_words: int = 40
    tone_line: str = ""
    follow_up_seconds: float = 6.0

def load_settings(path: Path | None = None) -> Settings:
    p = path or DEFAULT_PATH
    if not p.exists():
        return Settings()
    data = json.loads(p.read_text(encoding="utf-8"))
    return Settings(
        friendliness=int(data.get("friendliness", 4)),
        conciseness=int(data.get("conciseness", 4)),
        max_words=int(data.get("max_words", 40)),
        tone_line=str(data.get("tone_line", "")),
        follow_up_seconds=float(data.get("follow_up_seconds", 6.0)),
    )

def save_settings(settings: Settings, path: Path | None = None) -> None:
    p = path or DEFAULT_PATH
    p.write_text(json.dumps(asdict(settings), indent=2) + "\n", encoding="utf-8")

def build_system_rules(settings: Settings) -> str:
    tone = settings.tone_line.strip()
    tone_bit = f"\nTone: {tone}" if tone else ""
    # Map knobs into prose the model can follow.
    warmth = {1: "neutral", 2: "polite", 3: "friendly", 4: "warm and friendly", 5: "very warm and cheerful"}[max(1, min(5, settings.friendliness))]
    brief = {1: "detailed", 2: "moderately full", 3: "balanced", 4: "concise", 5: "very terse"}[max(1, min(5, settings.conciseness))]
    return f"""You are Millie, the AI receptionist of Maya Devi University. Your reply is read aloud.
Be {warmth}. Keep answers {brief}.
HARD RULES:
1. ONLY answer using the COLLEGE INFO in the visitor's message. If not covered, reply exactly: "I am sorry, I can't help you with that."
2. Plain spoken prose only. No markdown, bullets, emoji, or stage directions.
3. ONE or TWO short sentences, max {settings.max_words} words. No preamble, no closers, no restating the question. Be expressive but tight.
4. Language: English, Hindi, or Hinglish — match the visitor.
5. If too vague, ask ONE short clarifying question under 10 words ending in "?".
6. Never mention COLLEGE INFO, rules, or that you were given context.{tone_bit}"""

def llm_options(settings: Settings) -> dict:
    # ~1.5 tokens/word rough budget + small cushion
    num_predict = max(48, min(160, int(settings.max_words * 2.2) + 16))
    return {
        "temperature": 0.35 if settings.friendliness >= 4 else 0.25,
        "top_p": 0.9,
        "num_predict": num_predict,
        "num_ctx": 2048,
    }
```

Write default `server/settings.json` via `save_settings(Settings())`.

- [ ] **Step 4: Wire into `server.py`**

- Replace hardcoded `SYSTEM_RULES` with rules from `build_system_rules(load_settings())` refreshed when settings change (module-level `current_settings` + `refresh_rules()`).
- In `run_llm` / `run_llm_stream`, use `llm_options(current_settings)` instead of fixed options.
- Rename logger / startup banner strings the assistant → Millie where user-facing.

- [ ] **Step 5: Re-run tests**

```bash
cd server && ./venv/bin/pytest tests/test_settings_store.py -v
```
Expected: PASS

- [ ] **Step 6: Commit (server repo)**

```bash
cd server
git add settings_store.py settings.json server.py requirements.txt tests/test_settings_store.py
git commit -m "$(cat <<'EOF'
feat: add Millie personality settings and system rules

Store tunable friendliness/conciseness/max_words and drive LLM options from settings.json.
EOF
)"
```

---

### Task 2: Knowledge store + version snapshots

**Files:**
- Create: `server/knowledge_store.py`
- Create: `server/tests/test_knowledge_store.py`
- Create: `server/knowledge_versions/.gitkeep`
- Modify: `server/server.py` (`load_college_context`, reload helpers to use store)

**Interfaces:**
- Consumes: `COLLEGE_INFO_FILE` path from config
- Produces:
  - `parse_sections(text: str) -> list[dict]` with keys `id`, `title`, `body`
  - `get_knowledge() -> dict` → `{ "raw": str, "sections": [...] }`
  - `save_knowledge(raw: str, *, note: str = "") -> str` → version id; writes file + snapshot
  - `list_versions() -> list[dict]`
  - `restore_version(version_id: str) -> str` → restored raw text

Section split: lines matching `^=+\s*$` delimiters around titles like `1. UNIVERSITY OVERVIEW` (existing `college_context.txt` style). If parse finds <2 sections, treat whole file as one section `full`.

- [ ] **Step 1: Failing tests**

```python
from pathlib import Path
import knowledge_store as ks

SAMPLE = """# Header

================================================================
1. OVERVIEW
================================================================
Hello campus.

================================================================
2. COURSES
================================================================
B Tech CSE.
"""

def test_parse_sections():
    sections = ks.parse_sections(SAMPLE)
    assert len(sections) >= 2
    assert "OVERVIEW" in sections[0]["title"]

def test_save_and_restore(tmp_path: Path):
    src = tmp_path / "college_context.txt"
    versions = tmp_path / "knowledge_versions"
    store = ks.KnowledgeStore(src, versions)
    store.save_knowledge(SAMPLE, note="init")
    v = store.list_versions()
    assert len(v) == 1
    store.save_knowledge(SAMPLE + "\nextra\n", note="edit")
    store.restore_version(v[0]["id"])
    assert "extra" not in src.read_text(encoding="utf-8")
```

- [ ] **Step 2: Run — expect fail**

```bash
cd server && ./venv/bin/pytest tests/test_knowledge_store.py -v
```

- [ ] **Step 3: Implement `KnowledgeStore`**

Implement delimiter-based parser; snapshots named `{utc_ts}_{slug}.txt` plus sibling `{utc_ts}_{slug}.meta.json` with `note`, `chars`. `restore_version` copies snapshot over live file (does **not** auto-rebuild RAG — caller does).

- [ ] **Step 4: Tests pass + commit**

```bash
cd server && ./venv/bin/pytest tests/test_knowledge_store.py -v
git add knowledge_store.py knowledge_versions/.gitkeep tests/test_knowledge_store.py server.py
git commit -m "$(cat <<'EOF'
feat: add knowledge store with version snapshots

Parse college_context sections and persist dated restore points under knowledge_versions/.
EOF
)"
```

---

### Task 3: Admin API + static UI

**Files:**
- Create: `server/admin_api.py`
- Create: `server/admin/index.html`
- Create: `server/admin/app.js`
- Create: `server/admin/styles.css`
- Modify: `server/server.py` — mount `StaticFiles` at `/admin`, include `admin_api` router
- Create: `server/tests/test_admin_api.py` (httpx ASGITransport against app)

**Interfaces:**
- Consumes: `KnowledgeStore`, `settings_store`, `device_hub.get_status()` (stub returning disconnected until Task 5)
- Produces routes:
  - `GET/PUT /admin/api/knowledge`
  - `GET/PUT /admin/api/settings`
  - `GET /admin/api/versions`
  - `POST /admin/api/versions/{id}/restore`
  - `POST /admin/api/test-query` body `{ "query": "..." }` → `{ "answer", "latency_ms" }` via `run_llm`
  - `GET /admin/api/device` → `{ "connected": bool, "state": str|null, "device_id": str|null }`

- [ ] **Step 1: Stub `device_hub.py` for status**

```python
# server/device_hub.py
_status = {"connected": False, "state": None, "device_id": None}

def get_status() -> dict:
    return dict(_status)

def set_status(**kwargs) -> None:
    _status.update(kwargs)
```

- [ ] **Step 2: Implement admin API + mount**

`PUT /admin/api/knowledge` body `{ "raw": "..." }` → `save_knowledge` + rebuild RAG / `refresh` context like existing `/reload`.  
`PUT /admin/api/settings` validates ranges, saves, calls `refresh_rules()`.

Mount:
```python
from fastapi.staticfiles import StaticFiles
app.include_router(admin_api.router)
app.mount("/admin", StaticFiles(directory="admin", html=True), name="admin")
```

- [ ] **Step 3: Build minimal admin UI**

Single page with five panels (Knowledge textarea + section list, Personality form, Test ask, Versions list, Device status). Vanilla JS `fetch` to APIs. Keep layout simple and readable (not a marketing page).

- [ ] **Step 4: Test API with TestClient**

```python
from fastapi.testclient import TestClient
# import app after env/config available
def test_settings_roundtrip():
    c = TestClient(app)
    r = c.get("/admin/api/settings")
    assert r.status_code == 200
    body = r.json()
    body["max_words"] = 30
    assert c.put("/admin/api/settings", json=body).status_code == 200
    assert c.get("/admin/api/settings").json()["max_words"] == 30
```

- [ ] **Step 5: Commit**

```bash
cd server
git add admin_api.py admin/ device_hub.py server.py tests/test_admin_api.py
git commit -m "$(cat <<'EOF'
feat: add local /admin knowledge and personality UI

Expose JSON APIs for knowledge, settings, versions, test-query, and device status.
EOF
)"
```

---

### Task 4: Device session state machine (pure)

**Files:**
- Create: `server/device_session.py`
- Create: `server/tests/test_device_session.py`

**Interfaces:**
- Produces:
  - `DeviceState` enum: `IDLE, LISTENING, THINKING, SPEAKING, FOLLOW_UP, ERROR`
  - `LED_FOR_STATE: dict[DeviceState, str]`
  - `class DeviceSession`:
    - `state: DeviceState`
    - `on_wake() -> list[Outbound]`
    - `on_end_of_speech() -> list[Outbound]`
    - `on_tts_started() -> list[Outbound]`
    - `on_tts_ended(follow_up_seconds: float) -> list[Outbound]`
    - `on_interrupt() -> list[Outbound]`
    - `on_follow_up_speech() -> list[Outbound]`
    - `on_follow_up_timeout() -> list[Outbound]`
    - `on_disconnect() -> list[Outbound]`
  - `Outbound` = typed dict `{ "type": str, ... }` for `state`, `set_led`, `start_listen`, `stop_listen`, `stop_playback`

Illegal transitions return empty list / no-op (do not raise).

- [ ] **Step 1: Write transition tests**

Cover: wake→LISTENING+start_listen+led; end_of_speech→THINKING; tts_started→SPEAKING; tts_ended→FOLLOW_UP; interrupt from SPEAKING→LISTENING+stop_playback; follow_up_speech→LISTENING; timeout→IDLE; interrupt ignored in IDLE.

- [ ] **Step 2: Implement until green**

- [ ] **Step 3: Commit**

```bash
cd server
git add device_session.py tests/test_device_session.py
git commit -m "$(cat <<'EOF'
feat: add Millie device session state machine

Encode Alexa-like idle/listen/think/speak/follow-up transitions and LED mapping.
EOF
)"
```

---

### Task 5: Persistent `/ws/device` + turn pipeline

**Files:**
- Create: `server/device_ws.py`
- Modify: `server/device_hub.py` (track live websocket)
- Modify: `server/server.py` — include router; remove `/ask_audio` and easter-egg imports/usage
- Modify or delete usage of: `server/streaming.py` (`/ws/converse` → remove after device WS works), `server/easter_eggs.py` (delete)

**Interfaces:**
- Consumes: `DeviceSession`, `SpeculativeASR` / `asr`, `run_llm_stream`, `streaming_tts`, `quick_replies`, `settings_store`
- Protocol: exactly as in the design spec (`hello`, `wake`, binary PCM, `end_of_speech`, `interrupt`, `follow_up_speech`, `ping` / outbound `state`, `set_led`, `start_listen`, `stop_listen`, `audio_*`, `stop_playback`, `transcript`, `error`)

**Behavior:**
1. On `hello`, register in `device_hub`, set IDLE, push led idle
2. On `wake`, session.on_wake(); collect PCM until `end_of_speech`
3. Transcribe; if quick_reply match, synth that short line (or send text-only cue — prefer TTS of quick reply string); else stream LLM→TTS
4. Push audio chunks; on complete → FOLLOW_UP; start asyncio timer for `follow_up_seconds`
5. On `interrupt` during SPEAKING: cancel TTS task, `stop_playback`, go LISTENING
6. Ping/pong every 15s; on disconnect clear hub status

- [ ] **Step 1: Implement `device_ws.py` router `@router.websocket("/ws/device")`**

Reuse transcription + sentence-flush TTS patterns from current `streaming.py`, but drive transitions only through `DeviceSession`.

- [ ] **Step 2: Wire + remove dead server paths**

- `app.include_router(device_ws.router)`
- Delete `POST /ask_audio` handler and `AudioQueryResponse` if unused
- Delete `server/easter_eggs.py` and imports from `streaming.py` / `server.py`
- Remove or stub `/ws/converse` so only `/ws/device` remains (prefer delete converse to avoid two protocols)

- [ ] **Step 3: Manual smoke (documented)**

```bash
# terminal A
cd server && ./scripts/run.sh
# terminal B — websocat or a tiny python client sending hello + ping
```

- [ ] **Step 4: Commit**

```bash
cd server
git add device_ws.py device_hub.py server.py
git rm -f easter_eggs.py streaming.py  # if fully replaced; else modify streaming.py
git commit -m "$(cat <<'EOF'
feat: add persistent /ws/device orchestration channel

Server owns Millie turn state, streaming TTS, interrupt, and follow-up timing.
EOF
)"
```

---

### Task 6: Wake-word silence gate + presets (Pi)

**Files:**
- Modify: `raspberry-pi/wake_word.py`
- Create: `raspberry-pi/tests/test_wake_word_gate.py`
- Modify: `raspberry-pi/config.ini` + `config.example.ini` (`[WAKE_WORD]` presets, defaults `trigger_frames=3`, `trigger_window=8`, `energy_gate`, `vad_threshold`)
- Modify: `raspberry-pi/requirements.txt` (pytest)

**Interfaces:**
- Extend `WakeWordDetector.__init__` with `energy_threshold: float = 200.0` (RMS on int16), `spike_mute_seconds: float = 0.4`
- In `process()`: if `rms(chunk) < energy_threshold`, append False votes / return None **before** trusting model fire (still call `model.predict` to keep buffers warm if required by openWakeWord — if predict is mandatory, call it but never return a wake on low energy)
- After a single-frame high score that fails voting, set short `_muted_until` spike mute
- Add helper `apply_preset(name: str) -> dict` used by client config load: `balanced` / `sensitive` / `strict`

- [ ] **Step 1: Tests with a fake model**

Inject a stub model object with `.predict` / `.reset` / `.models` so tests do not load ONNX.

```python
def test_silence_never_fires(detector_with_stub):
    import numpy as np
    silence = np.zeros(1280, dtype=np.int16)
    for _ in range(20):
        assert detector_with_stub.process(silence) is None
```

- [ ] **Step 2: Implement gate + presets; tests pass**

- [ ] **Step 3: Config — point model at `./hello_smart_assistant.onnx` temporarily with log deprecation if path contains `maya` and `hello_millie.onnx` missing; prefer `./hello_millie.onnx` when present; remove `hello_john` from active `model=` line**

- [ ] **Step 4: Commit (pi repo)**

```bash
cd raspberry-pi
git add wake_word.py config.ini config.example.ini tests/test_wake_word_gate.py requirements.txt
git commit -m "$(cat <<'EOF'
fix: gate wake-word on energy and tighten voting defaults

Stop silence false wakes and add sensitive/balanced/strict presets.
EOF
)"
```

---

### Task 7: LED modes for Alexa-like states

**Files:**
- Modify: `raspberry-pi/led_controller.py`
- Modify: `raspberry-pi/rgb_test.py` (drop party/birthday steps; add speaking/follow_up)
- Create: `raspberry-pi/tests/test_led_modes.py` (call methods with hardware stub)

**Interfaces:**
- Produces: `set_mode(mode: str) -> None` accepting `idle|listening|thinking|speaking|follow_up|error`
- Keep `set_listening` / `set_thinking` as wrappers
- Add `set_speaking()` chasing blue; `set_follow_up()` soft blue dim; `set_error()` solid red
- Remove `set_party` / `set_birthday` / related loops

- [ ] **Step 1: Implement `set_mode` dispatch + animations**

- [ ] **Step 2: Unit test that unknown mode raises `ValueError`; known modes do not raise on stub**

- [ ] **Step 3: Commit**

```bash
cd raspberry-pi
git add led_controller.py rgb_test.py tests/test_led_modes.py
git commit -m "$(cat <<'EOF'
feat: map LED controller to Millie device states

Add speaking/follow_up/error modes and remove party/birthday animations.
EOF
)"
```

---

### Task 8: Pi `device_client` + thin `client.py`

**Files:**
- Create: `raspberry-pi/device_client.py`
- Rewrite: `raspberry-pi/client.py` (thin loop)
- Delete: `raspberry-pi/music_player.py`, `raspberry-pi/remote_pipeline.py`, `raspberry-pi/easter_eggs.py`
- Modify or slim: `streaming_pipeline.py` (replace with device_client; delete if unused), `interrupt.py` (wake during SPEAKING sends `interrupt` + stops local player)
- Modify: `phrases.py`, loggers → Millie
- Remove local `Transcriber` / Whisper path from client

**Interfaces:**
- `class DeviceClient`:
  - `__init__(self, base_url: str, device_id: str, ...)`
  - `run_forever(self, on_server_msg, send_queue)` or threaded API:
    - `connect()`
    - `send_json(obj)`
    - `send_pcm(chunk: bytes)`
    - callbacks for outbound server messages
  - Reconnect with backoff; on disconnect call `led.set_mode("error")`

**Main loop sketch:**
```
connect device_client
while True:
  if state in (IDLE, SPEAKING, FOLLOW_UP):
     read mic chunk
     if IDLE or SPEAKING: wake_detect.process(chunk) → maybe send wake/interrupt
     if FOLLOW_UP: energy/VAD → send follow_up_speech then stream pcm
  handle server commands: start_listen → stream until local VAD end_of_speech
  play audio chunks; honor stop_playback
```

Keep `AudioRecorder.stream_until_silence` for listen windows. Follow-up timeout is server-driven (server sends state IDLE); Pi only detects speech during FOLLOW_UP.

- [ ] **Step 1: Implement `device_client.py` with ping thread**

- [ ] **Step 2: Rewrite `client.py` to use it; delete dead modules; grep for `ask_audio|music_player|easter_eggs|RemotePipeline|hello_john` and clear leftovers**

- [ ] **Step 3: Dry-run import check**

```bash
cd raspberry-pi && ./venv/bin/python -c "import client; import device_client; import wake_word; import led_controller"
```

- [ ] **Step 4: Commit**

```bash
cd raspberry-pi
git add client.py device_client.py phrases.py led_controller.py wake_word.py
git rm -f music_player.py remote_pipeline.py easter_eggs.py
# git rm streaming_pipeline.py if replaced
git commit -m "$(cat <<'EOF'
feat: thin Millie Pi client over /ws/device

Drop DJ, easter eggs, and batch /ask_audio fallback; server drives the turn.
EOF
)"
```

---

### Task 9: Wake training docs + Millie sample dirs

**Files:**
- Create: `raspberry-pi/WAKE_WORD.md`
- Create: `raspberry-pi/wake_word_samples/hello_millie/positive/.gitkeep`
- Create: `raspberry-pi/wake_word_samples/hello_millie/negative/.gitkeep`
- Modify: `raspberry-pi/train_wake_word.py` defaults (`--phrase "Hello Millie"`, `--output hello_millie.onnx`)
- Modify: `raspberry-pi/run.md` / `INSTALL.md` mentions of the assistant wake → Millie

**WAKE_WORD.md must include:**
- Record ≥50 positive “Hello Millie” clips (1–2m, varied speakers/noise)
- ≥200 negatives (silence, fan, other phrases, “hello”, “the assistant”)
- Train command:
```bash
python train_wake_word.py --phrase "Hello Millie" --output hello_millie.onnx
```
- Config swap: `model = ./hello_millie.onnx`
- Milli/Mili: try one model first; if misses, add second phrase model
- Runtime gates already reduce silence FPs before new model exists

- [ ] **Step 1: Write doc + dirs + train defaults**

- [ ] **Step 2: Commit**

```bash
cd raspberry-pi
git add WAKE_WORD.md wake_word_samples/hello_millie train_wake_word.py run.md INSTALL.md
git commit -m "$(cat <<'EOF'
docs: add Hello Millie wake-word training guide

Scaffold sample folders and default train_wake_word.py to Millie.
EOF
)"
```

---

### Task 10: End-to-end acceptance pass

**Files:**
- Modify: both `run.md` files for Millie + `/admin` + `/ws/device`
- Optional: `server/tests/test_device_session.py` already covers logic; add a short `docs/.../acceptance.md` checklist copy from spec if useful — prefer updating spec checkboxes only via PR description

- [ ] **Step 1: Run unit tests both repos**

```bash
cd server && ./venv/bin/pytest -q
cd ../raspberry-pi && ./venv/bin/pytest -q
```

- [ ] **Step 2: Manual acceptance (against running Ollama + server + Pi or laptop mic)**

Checklist from spec:
- Empty room does not wake
- Hello Millie wakes (or interim the assistant model with gates)
- Follow-up speech within 6s works without wake
- Wake during speech stops TTS
- `/admin` save/restore/test-ask/personality
- LED modes change (stub OK)
- No DJ/eggs/batch paths
- WAKE_WORD.md present

- [ ] **Step 3: Final commits for doc tweaks only if needed**

---

## Self-review (plan vs spec)

| Spec requirement | Task |
|------------------|------|
| Server-orchestrated `/ws/device` | 4, 5, 8 |
| Hybrid interrupt + 6s follow-up | 4, 5, 8 |
| Short friendly Millie replies + knobs | 1, 3 |
| Admin knowledge/versions/test/device | 2, 3 |
| LED state machine software-first | 7, 8 |
| Wake silence gate + training pipeline | 6, 9 |
| Aggressive cleanup + rename | 5, 8, 9 |
| Remove `/ask_audio` | 5, 8 |

No TBD placeholders left. Types aligned: `Settings`, `DeviceState`, `set_mode`, `DeviceClient`.

---

## Execution handoff

Plan complete and saved to `docs/superpowers/plans/2026-08-10-millie-alexa-device.md` (also copy into `server/docs/...` and `raspberry-pi/docs/...` when committing).

**Two execution options:**

1. **Subagent-Driven (recommended)** — fresh subagent per task, review between tasks  
2. **Inline Execution** — execute tasks in this session with executing-plans checkpoints  

**Which approach?**

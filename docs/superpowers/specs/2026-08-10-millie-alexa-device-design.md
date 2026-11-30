# Millie Alexa-like Device — Design Spec

**Date:** 2026-08-10  
**Status:** Approved (conversation) — pending implementation plan  
**Repos:** `server/` and `raspberry-pi/` (separate git roots)

## Goal

Turn the the assistant receptionist stack into **Millie**: an Alexa-like campus device with accurate wake-word behavior, short friendly spoken answers, barge-in + follow-up, LED state feedback, a local browser admin for university knowledge/personality, and a **server-orchestrated** interaction loop. Strip unused DJ/easter-egg/batch paths.

## Decisions (locked)

| Topic | Choice |
|--------|--------|
| Persona / wake | Full rename to Millie; wake phrase “Hello Millie / Milli / Mili” |
| Barge-in | Hybrid: mid-speech needs wake word; follow-up window accepts speech without wake |
| Admin UI | Full: structured knowledge, personality knobs, test-ask, version history, device status |
| LEDs | Software state machine first; WS2812 wiring later (existing `led_controller` API) |
| Wake accuracy | Runtime silence/VAD guards now + Millie training pipeline/docs |
| Cleanup | Aggressive: drop DJ/music, party/birthday eggs, batch `/ask_audio` + local Whisper client |
| Architecture | Approach 3 — server-orchestrated device over persistent WebSocket |

## Architecture

One persistent WebSocket **`/ws/device`** from Pi → server. The server owns conversation state; the Pi is a thin endpoint for mic, speaker, local wake detect, and LED output.

```
┌─────────────┐  WS /ws/device   ┌──────────────────────────────┐
│  Raspberry  │◄───────────────►│  Millie Server                │
│  Pi (thin)  │  audio + cmds   │  State machine + ASR/LLM/TTS  │
│  wake/mic/  │                 │  Knowledge + personality      │
│  spk/LED    │                 │  Admin UI (:8000/admin)       │
└─────────────┘                 └──────────────────────────────┘
```

### Pi responsibilities

- Local wake-word detection → send `wake`
- Stream mic PCM when server commands `start_listen`
- Play TTS PCM chunks; on barge-in wake mid-speech → send `interrupt` and stop playback
- Apply LED commands from server
- Local energy + VAD silence gate so empty-room audio never scores as wake
- Reconnect loop; on disconnect show `ERROR` LED (red) — **no** local Whisper / batch fallback

### Server responsibilities

- Own state: `IDLE | LISTENING | THINKING | SPEAKING | FOLLOW_UP | ERROR`
- ASR → LLM → streaming TTS
- Push LED state on every transition
- Serve `/admin` + `/admin/api/*`
- Persist knowledge file, personality settings, knowledge version snapshots
- Apply personality settings into system rules / `num_predict` on each turn

### Protocol sketch (`/ws/device`)

**Pi → Server (JSON + binary):**

- `{"type":"hello","device_id":"..."}` — connect / register
- `{"type":"wake","model":"hello_millie"}` — wake fired
- `<binary>` — int16 mono PCM @ 16 kHz while listening
- `{"type":"end_of_speech"}` — local VAD says user finished
- `{"type":"interrupt"}` — wake during `SPEAKING`
- `{"type":"follow_up_speech"}` — energy/VAD speech during `FOLLOW_UP` (then stream PCM)
- `{"type":"ping"}` — keepalive

**Server → Pi (JSON + binary):**

- `{"type":"state","state":"LISTENING"}` — authoritative state
- `{"type":"set_led","mode":"listening|thinking|speaking|idle|error|follow_up"}`
- `{"type":"start_listen"}` / `{"type":"stop_listen"}`
- `{"type":"audio_start","sample_rate":22050}` + binary PCM chunks + `{"type":"audio_end","response":"..."}`
- `{"type":"stop_playback"}` — abort TTS on interrupt
- `{"type":"transcript","text":"..."}` — for Pi logs / optional local cues
- `{"type":"error","message":"..."}`

Evolve today’s `/ws/converse` into this persistent device channel (or replace it). Do not keep a parallel batch path on the Pi.

## Interaction flow

| State | LED mode | Behavior |
|--------|----------|----------|
| `IDLE` | `idle` (off or soft dim) | Pi wake-word only |
| `LISTENING` | `listening` (solid blue) | Mic up; ASR |
| `THINKING` | `thinking` (pulse) | LLM; optional short wait cue |
| `SPEAKING` | `speaking` (chasing/rotating blue) | TTS play; wake can interrupt |
| `FOLLOW_UP` | `follow_up` (soft blue) | **6s** default (config `follow_up_seconds`): speech without wake starts a turn |
| `ERROR` | `error` (solid red) | Server unreachable |

**Turn sequence**

1. Wake → server `LISTENING` + LED  
2. User speaks → `end_of_speech` → `THINKING`  
3. Stream TTS → `SPEAKING`  
4. `audio_end` → `FOLLOW_UP` (timer 6s default)  
5. Speech in follow-up → `LISTENING`; timer expiry with no speech → `IDLE`

**Barge-in (hybrid)**

- Mid-`SPEAKING`: only wake word → `interrupt` → stop playback, abort generation, enter `LISTENING`
- `FOLLOW_UP`: clear speech (energy + VAD) starts a turn without wake
- Echo guard: skip ~300ms mic after playback starts; boost wake threshold while speaking

**Reply style**

- Friendly, expressive, short: default **1–2 sentences, ~40 words max**
- Admin-tunable: friendliness, conciseness, max words, optional tone line
- Keep `num_predict` and system rules tight for CPU latency

## Wake word accuracy

### Runtime (ship before Millie model exists)

1. Hard silence gate: score wake only if frame energy **and** Silero VAD clear floors  
2. Stricter N-of-M voting: default `trigger_frames=3`, `trigger_window=8` (config)  
3. Short mute after unsustained score spikes  
4. Config presets: `sensitive` / `balanced` / `strict`  
5. `hello_smart_assistant.onnx` temporary only; log deprecation until `hello_millie.onnx` is present  

### Training pipeline

- Dirs: `raspberry-pi/wake_word_samples/hello_millie/{positive,negative}/`
- Primary phrase: **“Hello Millie”** (Milli/Mili via generalization; second ONNX only if needed)
- Doc: `raspberry-pi/WAKE_WORD.md` — sample counts, distance, noise, train command, config swap
- Default `train_wake_word.py` / config toward Millie; remove John/the assistant from **active** config

### Success criteria

- Near-zero empty-room / silence triggers  
- Reliable “Hello Millie” at ~1–2m in a quiet lobby  
- Document Milli/Mili fallback if one model is insufficient  

## Admin UI

**URL:** `http://<server-host>:8000/admin`  
**Auth:** none in v1 (LAN trust; same bind as today)

### Panels

1. **Knowledge** — parse `college_context.txt` into numbered sections; edit section or full text; Save writes file + snapshot under `knowledge_versions/`; Reload rebuilds RAG live  
2. **Personality** — friendliness, conciseness, max words (default ~40), optional tone line → `settings.json`; applied next turn  
3. **Test ask** — text → same LLM path → reply + latency (no TTS required)  
4. **Versions** — list / restore snapshots + reload  
5. **Device status** — Pi connected?, current state  

### API

- `GET/PUT /admin/api/knowledge`
- `GET/PUT /admin/api/settings`
- `GET /admin/api/versions`, `POST /admin/api/versions/{id}/restore`
- `POST /admin/api/test-query`
- `GET /admin/api/device`

Static HTML/JS/CSS served from `server/admin/` (or templates) by FastAPI `StaticFiles` + small JSON routes. No separate frontend build required for v1.

## LED software API

Extend `led_controller.LEDController` with modes matching protocol: `idle`, `listening`, `thinking`, `speaking`, `follow_up`, `error`. Keep no-op stub when hardware missing. Drop party/birthday animations with easter eggs. Wire later to WS2812 SPI/GPIO 10 as already documented in code.

## Cleanup / rename

### Remove

- DJ / YouTube music (`music_player.py`, `hello_john`, `dj_model`, related client branches)
- Party / birthday easter eggs and LED modes
- Pi batch `/ask_audio` fallback and local Whisper client path
- Unused helpers only reachable from those paths

### Keep

- Device WebSocket core, wake detect, interrupt, LED controller, quick replies (greetings), RAG, server TTS/ASR

### Rename

- User-facing persona, logs, phrases, system prompt → **Millie**
- University knowledge content remains **Maya Devi University**

Remove Pi `/ask_audio` client usage entirely. Remove server `POST /ask_audio` in the same change set unless a remaining internal caller needs it; admin **Test ask** is text-only and must not depend on `/ask_audio`.

## File / module impact (indicative)

**Server**

- New: `admin/` UI + API routes; `settings.json`; `knowledge_versions/`
- Rework: `streaming.py` → persistent `/ws/device` state machine; `server.py` personality injection + Millie rules
- Trim: easter egg short-circuits if removed

**Pi**

- Rework: `client.py` thin device loop; `streaming_pipeline.py` → long-lived device socket; `wake_word.py` silence gate; `led_controller.py` speaking/follow_up; `interrupt.py` aligned with server `stop_playback`
- New: `WAKE_WORD.md`; `wake_word_samples/hello_millie/`
- Delete/stop using: `music_player.py`, DJ paths, easter egg handlers, remote batch fallback

## Non-goals (this iteration)

- Multi-device fleet management / cloud auth  
- True barge-in on arbitrary non-wake speech mid-TTS  
- Hardware LED bring-up on a specific strip (API only)  
- Collecting Millie training audio inside this change set (pipeline + docs only)

## Risks

- Persistent WS increases reconnect / half-open socket edge cases — need ping/pong + clear Pi reconnect  
- Moving orchestration to server makes the device unusable offline — accepted for Approach 3  
- Wake accuracy until Millie ONNX exists will be limited; runtime gates must stop silence FPs regardless  

## Acceptance checklist

- [ ] Empty room does not wake Millie  
- [ ] “Hello Millie” wakes; follow-up speech works without wake within window  
- [ ] Wake during speech stops TTS and listens  
- [ ] Replies are friendly, short, expressive; admin knobs change next answer  
- [ ] `/admin` edits knowledge with versions + restore; test-ask works  
- [ ] LED modes update across states (stub OK without hardware)  
- [ ] DJ/eggs/batch client paths gone; persona is Millie  
- [ ] WAKE_WORD.md documents training and config swap  

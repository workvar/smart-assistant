# Smart Assistant architecture (v2, thin device)

Smart Assistant is a voice receptionist. A Raspberry Pi 4 sits at the desk with a microphone,
a speaker and an LED strip. A server (a MacBook Pro for testing, a Windows machine
in production) does all of the thinking.

The design goal is simple: **the Pi only moves audio and shows state**. Every
decision (wake word, noise reduction, voice activity, end of speech, interruption,
speech recognition, the LLM, speech synthesis) runs on the server.

```
 Raspberry Pi 4 (thin)                      Server (Mac / Windows)
 ┌──────────────────────┐   /ws/device   ┌─────────────────────────────────────────┐
 │ mic  -> 32 ms frames ├──────────────► │ AudioPipeline (per device)               │
 │                      │  binary + JSON │   ring buffer -> denoise -> Silero VAD   │
 │ speaker <- PCM       │ ◄──────────────┤   wake (openWakeWord) -> ASR verify      │
 │ LEDs / earcons       │   state, cues  │   endpointer, barge-in detector          │
 │ reconnect + heartbeat│                │ DeviceSession (state machine)            │
 └──────────────────────┘                │   TurnRunner: RAG -> LLM -> TTS stream   │
                                         │ Knowledge store (SQLite + embeddings)    │
 Browser (any LAN machine)               │ Wake trainer (jobs)                      │
 ┌──────────────────────┐   /graphql     │ EventBus -> GraphQL subscriptions        │
 │ Admin UI (React)     │ ◄────────────► │ Admin UI static files (/admin)           │
 └──────────────────────┘                └─────────────────────────────────────────┘
```

## Why the wake word runs on the server

* The Pi stays cool and simple: capture, send, play. Roughly 256 kbit/s of PCM on a
  LAN is negligible.
* The server can afford a **two-stage wake check**: openWakeWord scores every frame,
  and every hit is re-checked by Whisper against the wake phrases before the assistant
  commits. This removes most false triggers that a single small model produces.
* Training samples can be recorded **from the Pi's own microphone** in the real
  room, because the server already receives that stream.
* A newly trained model goes live instantly. Nothing is copied to the Pi.

Trade-off: if the server or the network is down, the device cannot wake. The Pi
shows a red LED and reconnects automatically.

## Device states

The server owns the state and pushes it to the Pi (LEDs, earcons) and to the
admin UI (live activity feed). Nobody has to guess what the assistant is doing.

| State | Meaning | Pi LED | Earcon |
|-------|---------|--------|--------|
| `offline` | Pi cannot reach the server | solid red | none |
| `idle` | Waiting for the wake word | off / dim | none |
| `waking` | Wake word heard, being verified (about 200 ms) | soft blue | none |
| `listening` | Recording the request | solid blue | rising chirp |
| `thinking` | Transcribing, searching knowledge, generating | pulsing violet | none |
| `speaking` | Playing the answer | chasing cyan | none |
| `follow_up` | A few seconds where you can speak without the wake word | soft blue breathing | none |
| `error` | Something failed in the turn | red flash | low tone |
| `training` | Recording a wake word sample | amber | start beep, ok/bad tone |

Each turn also emits fine-grained **activity events** (`wake_detected`,
`wake_rejected`, `speech_started`, `transcript`, `knowledge_hits`,
`llm_first_token`, `tts_first_audio`, `barge_in`, `interrupt_classified`,
`turn_done`, ...). The admin UI shows them as a timeline, which is the "queue"
the user sees: what was heard, where the request is in the pipeline, and why.

## Audio pipeline (server, per device)

1. **Ring buffer** keeps the last 12 s of raw audio. It provides pre-roll (the
   first syllable is never lost) and the source for training samples.
2. **Denoiser** (configurable): `spectral` (built in, streaming Wiener filter with
   a tracked noise floor, no extra dependencies), `rnnoise` (if `pyrnnoise` is
   installed) or `none`. A high-pass filter always removes rumble and DC.
3. **Silero VAD** gives a speech probability per 32 ms frame.
4. **Wake detector** (openWakeWord) with guards: VAD gate, N-of-M frame voting,
   refractory period, stricter threshold while the assistant is speaking.
5. **Wake verifier**: Whisper transcribes the 2 s before the hit with **no
   prompt** (priming it with the phrase would make it "hear" the phrase in
   noise). A fuzzy phonetic match against the wake phrases decides; the
   profile's confusables are used only as training negatives. If the
   assistant just said its own wake phrase, the hit is rejected as echo. If
   Whisper is not loaded yet, the detector is trusted. Verification runs in parallel with listening:
   the device starts listening immediately and quietly cancels if the check fails.
6. **Endpointer**: decides when the user is done. Default 700 ms of silence;
   extended to 1.4 s when the speculative transcript ends in an unfinished phrase
   ("and", "the", "um", ...). Times out after 6 s of no speech or 15 s total.
7. **Speculative ASR** starts Whisper during the trailing silence so the transcript
   is usually ready the moment the endpointer fires.

## Interruptions

The assistant handles three situations.

**Barge-in while it speaks.** The detector needs sustained speech
(350 ms, VAD above a raised threshold) that is clearly louder than the echo floor
the server measures during playback. On a candidate the server **ducks** the Pi
volume at once (it feels instant), transcribes the candidate, and rejects it if it
is empty or matches what the assistant was just saying (echo). Otherwise it stops audio,
cancels generation and keeps recording from the start of the interruption. Saying
the wake word mid-answer interrupts straight away.

**Speaking while it thinks.** If the user adds something before the answer
starts, generation is cancelled and the new speech is captured. When it is
finalized, the classifier decides whether it **continues** the first request
(merged into one question), **corrects** it ("no, I meant...", replaces it) or is a
**new topic**.

**What the interruption means.** Every interruption is classified:

| Kind | Examples | Behaviour |
|------|----------|-----------|
| `stop` | "stop", "cancel", "never mind", "bas", "ruko" | Stop, short acknowledgement tone, follow-up window |
| `repeat` | "say that again", "repeat" | Replays the last answer |
| `related` | follow-up or refinement of the same question | LLM gets the original question, what the assistant had said so far and the new words |
| `new_topic` | an unrelated question | Answered on its own; the cut-off answer is kept in history as interrupted |

Relatedness uses embedding similarity (falling back to word overlap) plus cue
words ("and", "also", "what about", "instead").

## Conversation memory

History is kept per device and cleared after 2 minutes of silence, because a
receptionist usually talks to a new visitor each time.

## Knowledge

Documents (PDF, TXT, Markdown, or notes typed in the UI) are stored in SQLite,
split into chunks and embedded with Ollama (`nomic-embed-text`). Retrieval is
hybrid: cosine similarity plus keyword overlap, so it still works if the
embedding model is missing. Notes can be **pinned** (always included, for things
like opening hours). The active profile's knowledge file is imported on first run.

## Wake word training

Samples come from three places in the admin UI: recorded on the **Pi's mic**,
recorded in the **browser**, or **uploaded** files. Every sample is checked as it
arrives (length, level, clipping, signal-to-noise, speech present, and for
positives whether Whisper hears the phrase) and is shown as accepted or rejected
with a reason. During Pi recordings the device beeps and flashes amber, then green
or red. Training adds TTS voices (all Kokoro voices) and augmentation (room
reverb, noise, speed and gain), extracts openWakeWord embeddings, trains a
classifier, evaluates it on held-out data and reports false accepts and misses.
One click activates the model.

## Code map

```
server/
  app/
    main.py            FastAPI app factory, lifespan, static admin UI
    config.py          Typed settings from config.ini
    events/            In-process event bus (pub/sub)
    audio/             frames, ring buffer, filters, denoise, VAD, levels
    wake/              detector, verifier, phrase matching, model registry
    speech/            ASR and TTS adapters, echo guard, sentence splitter
    dialog/            LLM client, prompts, history, interruption classifier
    device/            protocol, hub, WebSocket endpoint, session, turn runner,
                       endpointer, barge-in detector
    knowledge/         SQLite store, ingest (PDF/text), chunker, retriever
    training/          sample store, quality checks, trainer, jobs
    api/               GraphQL schema (queries, mutations, subscriptions)
  admin-ui/            React + TypeScript + Vite source for /admin
client/
  smart_assistant_client/         thin device: mic, player, link, LEDs, earcons
```

See [PROTOCOL.md](PROTOCOL.md) for the wire format and
[DEVELOPMENT.md](DEVELOPMENT.md) for running it.

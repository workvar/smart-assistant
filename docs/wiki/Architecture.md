# Architecture

## Principle

**The device moves audio and shows state. The server decides everything.** The Raspberry Pi has no speech models, no wake word, no voice detection. This keeps the Pi cheap, cool and replaceable, puts all the intelligence where the CPU (and GPU) is, and means one change on the server improves every device.

## Components

```mermaid
flowchart TB
    subgraph Pi["Raspberry Pi: client/smart_assistant_client"]
        AIO[audio_io<br/>PyAudio callbacks] --> LINK[link<br/>WebSocket, reconnect]
        LINK --> DEV[device<br/>applies commands]
        DEV --> MIX[mixer<br/>streams, ducking, fades]
        DEV --> LEDS[leds<br/>WS2812 patterns]
        MIX --> AIO
    end
    subgraph Server["Server: server/app"]
        WS[device/ws<br/>handshake, heartbeat] --> SESS[device/session<br/>state machine]
        SESS --> PIPE[device/pipeline<br/>ring buffers, denoise, VAD, levels]
        SESS --> WAKE[wake/<br/>detector, verifier, registry]
        SESS --> CAP[device/capture<br/>endpointing]
        SESS --> BARGE[device/barge_in]
        SESS --> TURN[device/turn<br/>answer runner]
        TURN --> KN[knowledge/<br/>store, retriever]
        TURN --> LLM[dialog/llm<br/>Ollama]
        TURN --> TTS[speech/tts<br/>Kokoro, Piper]
        SESS --> ASR[speech/asr<br/>faster-whisper]
        SESS --> BUS[events/bus]
        API[api/<br/>GraphQL] --> BUS
        API --> KN
        API --> TRAIN[training/<br/>samples, trainer, jobs]
    end
    LINK <-->|/ws/device| WS
    UI[Admin console<br/>React] <-->|/graphql| API
```

| Package | Responsibility |
|---------|----------------|
| `app/main.py` | App factory, background model loading, admin console hosting |
| `app/config.py` | Static configuration from `config.ini` |
| `app/settings.py` | Runtime settings with metadata, validation and persistence |
| `app/services.py` | Container of long-lived services shared by sessions and the API |
| `app/events/` | In-process publish/subscribe bus with a short history |
| `app/audio/` | PCM helpers, ring buffer, high-pass filter, spectral denoiser, Silero VAD, level meter |
| `app/wake/` | Stage-one detector, stage-two verifier, phonetic phrase matching, model registry |
| `app/speech/` | Whisper ASR, TTS service, sentence splitting, echo guard, transcript fixes |
| `app/dialog/` | Ollama client, prompt building, conversation memory, interruption classification |
| `app/device/` | Protocol, socket endpoint, hub, session state machine and its helpers |
| `app/knowledge/` | SQLite store, text extraction, chunking, hybrid retrieval, ingestion |
| `app/training/` | Sample store, quality checks, synthesis, augmentation, features, classifier, jobs |
| `app/api/` | GraphQL types, queries, mutations, subscriptions |
| `admin-ui/` | React and TypeScript admin console, built with Vite |
| `personalization/` | Profiles: name, wake phrases, prompt rules, quick replies |

## Device states

The server owns the state and pushes every change to the Pi and the admin console.

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> waking: wake word (stage one)
    waking --> listening: verified
    waking --> idle: rejected
    listening --> thinking: end of speech
    listening --> idle: nothing said
    thinking --> speaking: first audio
    thinking --> listening: visitor adds more
    speaking --> follow_up: playback drained
    speaking --> listening: interrupted
    follow_up --> listening: speech, no wake word needed
    follow_up --> waking: wake word
    follow_up --> idle: window expires
    idle --> training: record sample
    training --> idle
```

`offline` exists only on the Pi, while it cannot reach the server.

## One request, end to end

```mermaid
sequenceDiagram
    participant V as Visitor
    participant P as Pi
    participant S as Session
    participant W as Whisper
    participant K as Knowledge
    participant L as Ollama
    participant T as TTS
    V->>P: "Hello Smart Assistant"
    P->>S: mic frames (continuous)
    S->>S: openWakeWord hit
    S-->>P: state waking
    S->>W: verify last 2 s
    W-->>S: "hello smart assistant"
    S-->>P: state listening, cue wake
    V->>P: "what are the hostel fees?"
    S->>W: speculative transcript during the pause
    S->>S: endpointer: end of speech
    S-->>P: state thinking
    S->>K: retrieve passages
    S->>L: stream answer
    L-->>S: tokens
    S->>T: first sentence
    S-->>P: play_start, state speaking, audio
    S->>T: next sentences while the first plays
    S-->>P: play_end
    P->>S: playback drained
    S-->>P: state follow_up
```

## Latency budget

The design hides most work inside time the visitor is already waiting through:

| Step | Typical (CPU) | How it is hidden |
|------|---------------|------------------|
| Wake verification | 150 to 400 ms | Recording starts before it finishes |
| End-of-speech wait | 700 ms | Required to know the visitor is done |
| Speech recognition | 200 to 600 ms | Started speculatively 280 ms into the trailing silence; usually already done |
| Knowledge search | 20 to 80 ms | |
| LLM first sentence | 300 to 1500 ms | Answers are short; the system prompt is kept identical so Ollama reuses its cache |
| TTS first audio | 100 to 300 ms | Synthesis runs one sentence ahead of playback |

## Robustness

- **Heartbeat both ways.** The server pings every 5 s and closes silent sockets after 15 s; the Pi reconnects with backoff and treats 15 s without data as a dead link.
- **Stale audio cannot leak.** Every playback stream has an id. After a stop, the Pi drops late packets for that stream.
- **Short device buffer.** Audio is paced to stay 1.2 s ahead of real time, so a stop is instant and the server knows which words were heard.
- **Priority control channel.** Commands such as `stop_audio` jump ahead of queued audio.
- **Failure isolation.** A failed speculative transcript or barge-in check falls back to the normal path; only a failure in the main turn ends it, with an error chirp.
- **Background model loading.** The server accepts connections immediately; the console shows each model as it becomes ready.
- **Graceful degradation.** No embedding model: keyword search. No Kokoro: Piper. No Silero model: an energy-based voice detector.

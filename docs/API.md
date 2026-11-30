# Admin API

The admin UI talks to the server over **GraphQL** at `/graphql` (queries and
mutations over HTTP, subscriptions over WebSocket using the
`graphql-transport-ws` protocol). The full schema is in
[schema.graphql](schema.graphql); regenerate it with

```bash
cd server && venv/bin/python -c "from app.api.schema import schema; print(schema.as_str())" > ../docs/schema.graphql
```

Open `http://localhost:8000/graphql` in a browser for the interactive GraphiQL
explorer.

Three plain HTTP routes remain where GraphQL does not fit:

| Route | Purpose |
|-------|---------|
| `GET /health` | Liveness for scripts and monitors |
| `GET /media/samples/{id}.wav` | Play back a training sample |
| `WS /ws/device` | The Pi's audio link (see [PROTOCOL.md](PROTOCOL.md)) |

Files (documents, audio samples) are uploaded with the GraphQL multipart request
spec: a `multipart/form-data` body with `operations`, `map` and the files.

## Status and live data

| Operation | Returns |
|-----------|---------|
| `query status` | Versions, which models are loaded (`asrReady`, `ttsReady`, `llmReady`, `embeddingsReady`), assistant name, wake phrases, active wake model |
| `query devices` | Connected devices: state, mic level, noise floor, round trip, wake scores |
| `query events(limit, topics)` | Recent activity (topics: `device`, `turn`, `knowledge`, `training`, `system`) |
| `subscription events(topics)` | Activity as it happens |
| `subscription telemetry(intervalMs)` | Device snapshots several times a second (drives the state orb and level meters) |

Turn events, in the order a request produces them: `wake_detected`,
`wake_verified` or `wake_rejected`, `speech_started`, `listening_done`, `asr`,
`transcript`, `intent` or `interrupt_classified`, `knowledge`,
`llm_first_token`, `tts_first_audio`, `turn_done`. Interruptions add
`barge_in_candidate`, `barge_in_rejected`, `barge_in` and
`interrupted_while_thinking`.

## Knowledge

| Operation | Notes |
|-----------|-------|
| `query documents` | All documents, pinned first |
| `query documentContent(id)` / `documentChunks(id)` | Full text, or the passages it was split into |
| `mutation uploadDocuments(files)` | PDF, DOCX, TXT, MD, CSV, HTML up to 25 MB. Returns a per-file `error` instead of failing the batch |
| `mutation createNote(title, text, pinned)` | Typed knowledge. Pinned notes go into every answer |
| `mutation updateDocument(id, title, enabled, pinned, content)` | Changing `content` re-indexes |
| `mutation deleteDocument(id)` | |
| `mutation reindexKnowledge` | Re-embed everything (after installing the embedding model) |
| `mutation askText(question)` | Answer a typed question exactly as a voice turn would, with the passages used and latency |

```graphql
mutation { askText(question: "What are the hostel fees?") { answer latencyMs hits { title score } } }
```

## Wake word

| Operation | Notes |
|-----------|-------|
| `query training` | Wake phrases, sample counts against suggested targets, synthetic voice count, whether a run is in progress |
| `query samples(kind)` | `positive`, `negative` or `background` |
| `mutation recordSample(kind, deviceId, seconds)` | Records from the device mic with beep and LED feedback; returns the graded sample |
| `mutation uploadSamples(kind, files, source)` | Browser recordings (`source: "browser"`) or files |
| `mutation setSampleAccepted(id, accepted)` | Override the automatic check |
| `mutation deleteSample(id)` | |
| `mutation startTraining(name, phrases, activate)` | Starts a background run; follow it with `events(topics: ["training"])` |
| `query trainingJobs` | Past and current runs with metrics |
| `query wakeModels` | Trained, profile and built-in models; `active` marks the one in use |
| `mutation activateWakeModel(id)` / `deleteWakeModel(id)` | Switching is instant on all devices |

Every sample comes back with `accepted`, `reasons` (why it was not used),
`warnings`, `transcript` and `metrics` (duration, peak, clipping, noise floor,
signal to noise, speech seconds, phrase score).

## Settings and devices

| Operation | Notes |
|-----------|-------|
| `query settings` | `values` (current) and `schema` (label, help, min, max, options for each field) |
| `mutation updateSettings(patch)` | Partial JSON, e.g. `{wake: {threshold: 0.6}}`. Validated; an invalid patch changes nothing |
| `mutation deviceSay(text, deviceId)` | Speaker test |
| `mutation resetConversation(deviceId)` | Forget the current visitor's conversation |

`deviceId` is optional everywhere; it defaults to the first connected device.

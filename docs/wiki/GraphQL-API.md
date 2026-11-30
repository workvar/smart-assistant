# GraphQL API

The admin console uses one GraphQL endpoint, **`/graphql`**:

- Queries and mutations: HTTP `POST` with JSON `{"query": ..., "variables": ...}`.
- Subscriptions: WebSocket using the `graphql-transport-ws` protocol.
- File uploads: the GraphQL multipart request spec (`multipart/form-data` with `operations`, `map` and the files).
- Interactive explorer: open `http://<server>:8000/graphql` in a browser (GraphiQL).

The full schema is on [GraphQL Schema](GraphQL-Schema) (source: `docs/schema.graphql`); curl and WebSocket examples, uploads and error handling are on [API Overview](API-Overview). Regenerate it after changing the API:

```bash
cd server && venv/bin/python -c "from app.api.schema import schema; print(schema.as_str())" > ../docs/schema.graphql
```

Three plain HTTP routes remain where GraphQL does not fit:

| Route | Purpose |
|-------|---------|
| `GET /health` | Liveness: `{"ok":true,"version":"2.0.0","asr":true,"tts":true,"devices":1}` |
| `GET /media/samples/{id}.wav` | Audio of a training sample |
| `WS /ws/device` | The device audio link; see [Device Protocol](Device-Protocol) |

`deviceId` arguments are optional everywhere and default to the first connected device. Errors come back in the standard GraphQL `errors` array with a readable message ("no device is connected", "wake.threshold must be <= 0.99").

## Status and live data

```graphql
query {
  status { version asrReady ttsReady llmReady embeddingsReady asrError ttsError
           assistantName wakePhrases activeWakeModel }
  devices { id state turnId rttMs levelDb noiseFloorDb droppedFrames wakeModel wakeScores stats historyTurns }
  events(limit: 50, topics: ["turn"]) { id ts topic kind deviceId turnId data }
}
```

```graphql
subscription { events(topics: ["turn", "device"]) { id ts kind turnId data } }
subscription { telemetry(intervalMs: 200) { id state levelDb } }
```

Event kinds are listed in [Events Reference](Events-Reference).

## Knowledge

| Operation | Notes |
|-----------|-------|
| `documents` | All documents, pinned first |
| `documentContent(id)` | Full extracted text |
| `documentChunks(id)` | The passages it was split into |
| `uploadDocuments(files)` | Returns `[{filename, documentId, error}]`; one bad file does not fail the batch |
| `createNote(title, text, pinned)` | Typed knowledge |
| `updateDocument(id, title, enabled, pinned, content)` | Changing `content` re-indexes |
| `deleteDocument(id)` | |
| `reindexKnowledge` | Re-embed all documents; returns the count |
| `askText(question)` | Answer as a voice turn would: `answer`, `latencyMs`, `pinned`, `hits {title text score}` |

```graphql
mutation { createNote(title: "Office hours", text: "Open 9 am to 5 pm, Monday to Saturday.", pinned: true) { id status } }
mutation { askText(question: "When is the office open?") { answer latencyMs hits { title score } } }
```

Uploading with curl:

```bash
curl http://localhost:8000/graphql \
  -F operations='{"query":"mutation($files:[Upload!]!){uploadDocuments(files:$files){filename documentId error}}","variables":{"files":[null]}}' \
  -F map='{"0":["variables.files.0"]}' \
  -F 0=@prospectus.pdf
```

## Wake word

| Operation | Notes |
|-----------|-------|
| `training` | `phrases`, `counts {kind total accepted target}`, `syntheticVoices`, `busy` |
| `samples(kind)` | `positive`, `negative` or `background`; each with `accepted reasons warnings transcript metrics durationS source url` |
| `recordSample(kind, deviceId, seconds)` | Records on the device with beep and LED feedback, returns the graded sample. Fails if the device is busy |
| `uploadSamples(kind, files, source)` | `source: "browser"` for browser recordings, otherwise `"upload"` |
| `setSampleAccepted(id, accepted)` | Override the automatic check |
| `deleteSample(id)` | |
| `startTraining(name, phrases, activate)` | Starts a background run and returns the job; follow it with `events(topics: ["training"])` |
| `trainingJobs` | Runs with `status stage progress message modelId metrics warnings error` |
| `wakeModels` | `id name source phrases createdAt metrics available active` |
| `activateWakeModel(id)` | Switches every device; also applies the model's suggested threshold |
| `deleteWakeModel(id)` | Trained models only |

Sample `metrics`: `duration_s`, `peak_dbfs`, `clipped_pct`, `noise_floor_dbfs`, `snr_db`, `speech_s`, `phrase_score`. Model `metrics`: `recall`, `false_accepts`, `negatives`, `positives`, `threshold`, `cv_f1` and sample counts.

## Settings and devices

| Operation | Notes |
|-----------|-------|
| `settings` | `values` (current settings as JSON) and `schema` (label, help, min, max, options per field) |
| `updateSettings(patch)` | Partial update, validated as a whole; an invalid patch changes nothing |
| `deviceSay(text, deviceId)` | Speaker test |
| `resetConversation(deviceId)` | Clear the current visitor's history |

```graphql
mutation { updateSettings(patch: {listen: {end_silence_ms: 900}, reply: {max_words: 30}}) { values } }
```

## From TypeScript

The admin console's client is a good starting point (`server/admin-ui/src/api/`):

```ts
import { gql } from "./api/client";
const { askText } = await gql<{ askText: { answer: string } }>(
  `mutation($q: String!) { askText(question: $q) { answer } }`, { q: "Where is the library?" });
```

# API Overview

The server exposes one HTTP port (8000 by default). Everything goes through it.

| Route | Method / kind | Auth | Purpose | Detail |
|-------|---------------|------|---------|--------|
| `/` | GET | none | Redirect to `/admin/` | |
| `/admin/{path}` | GET | none | Admin console (single-page app from `server/admin-ui/dist`) | [Admin Console](Admin-Console) |
| `/graphql` | POST, GET | none | GraphQL queries and mutations; GraphiQL explorer in a browser | [GraphQL API](GraphQL-API), [GraphQL Schema](GraphQL-Schema) |
| `/graphql` | WebSocket | none | GraphQL subscriptions, `graphql-transport-ws` subprotocol | [GraphQL API](GraphQL-API) |
| `/health` | GET | none | Liveness and readiness | below |
| `/media/samples/{id}.wav` | GET | none | Download a wake word training sample | below |
| `/ws/device` | WebSocket | none | Desk device audio and control link | [Device Protocol](Device-Protocol) |
| `/docs`, `/redoc`, `/openapi.json` | GET | none | FastAPI's generated docs for the plain HTTP routes | |

> **No authentication.** Every route is open and CORS allows any origin. Keep the server on a trusted LAN; see [Deployment and Operations](Deployment-and-Operations#security).

## `GET /health`

```bash
curl http://localhost:8000/health
```

```json
{"ok": true, "version": "2.0.0", "asr": true, "tts": true, "devices": 1}
```

| Field | Meaning |
|-------|---------|
| `ok` | Always `true` if the process answers |
| `version` | Server version (`app/__init__.py`) |
| `asr` | Whisper finished loading |
| `tts` | Voices finished loading |
| `devices` | Connected desk devices |

Use it for monitors and start-up scripts. For the language model and embeddings, query `status` over GraphQL.

## `GET /media/samples/{id}.wav`

Returns `audio/wav` (16 kHz, 16-bit mono) for a sample id from the `samples` query, or `404` if it does not exist. The `Sample.url` field already holds this path.

## GraphQL over HTTP

Send a JSON body with `query` and optional `variables`. Successful and failed operations both return HTTP 200; check the `errors` array.

```bash
curl -s http://localhost:8000/graphql \
  -H 'Content-Type: application/json' \
  -d '{"query":"{ status { version asrReady ttsReady llmReady embeddingsReady assistantName wakePhrases activeWakeModel } }"}'
```

With variables:

```bash
curl -s http://localhost:8000/graphql -H 'Content-Type: application/json' -d '{
  "query": "mutation($q: String!) { askText(question: $q) { answer latencyMs hits { title score } } }",
  "variables": {"q": "What are the hostel fees?"}
}'
```

Error example (unknown setting):

```json
{"data": null, "errors": [{"message": "unknown setting wake.foo", "path": ["updateSettings"], "locations": [...]}]}
```

Errors you will see in practice:

| Message | Cause |
|---------|-------|
| `no device is connected` / `device X is not connected` | A device mutation with no connected device, or a wrong `deviceId` |
| `device is busy (speaking)` | `deviceSay` while a turn is running |
| `unknown setting ...`, `... must be >= ...`, `... must be one of ...` | `updateSettings` validation; nothing was changed |
| `kind must be one of positive, negative, background` | Sample mutations |
| `model not found` | `activateWakeModel` with an unknown or missing file |
| `question is empty` | `askText("")` |
| Ollama connection message | `askText` while Ollama is down |

## File uploads

Uploads use the [GraphQL multipart request spec](https://github.com/jaydenseric/graphql-multipart-request-spec): a `multipart/form-data` body with `operations`, `map` and the files.

```bash
curl -s http://localhost:8000/graphql \
  -F operations='{"query":"mutation($f: [Upload!]!) { uploadDocuments(files: $f) { filename documentId error } }","variables":{"f":[null,null]}}' \
  -F map='{"0":["variables.f.0"],"1":["variables.f.1"]}' \
  -F 0=@prospectus.pdf -F 1=@fees.docx
```

Wake word samples (WAV, or MP3/M4A/WebM when ffmpeg is installed):

```bash
curl -s http://localhost:8000/graphql \
  -F operations='{"query":"mutation($f: [Upload!]!) { uploadSamples(kind: \"positive\", files: $f) { id accepted reasons } }","variables":{"f":[null]}}' \
  -F map='{"0":["variables.f.0"]}' \
  -F 0=@take1.wav
```

Limits: documents up to 25 MB each in `.pdf .docx .txt .md .markdown .csv .html .htm`. A failed file returns an `error` for that file instead of failing the batch.

## GraphQL subscriptions

Connect a WebSocket to `ws://<server>:8000/graphql` with subprotocol `graphql-transport-ws`, send `connection_init`, then `subscribe`:

```js
import { createClient } from "graphql-ws";
const client = createClient({ url: "ws://192.168.1.20:8000/graphql" });
client.subscribe(
  { query: 'subscription { events(topics: ["turn"]) { ts kind deviceId turnId data } }' },
  { next: (m) => console.log(m.data), error: console.error, complete: () => {} },
);
```

Python, with the `websockets` package:

```python
import asyncio, json, websockets

async def main():
    async with websockets.connect("ws://localhost:8000/graphql", subprotocols=["graphql-transport-ws"]) as ws:
        await ws.send(json.dumps({"type": "connection_init"}))
        await ws.recv()  # connection_ack
        await ws.send(json.dumps({"id": "1", "type": "subscribe",
                                  "payload": {"query": "subscription { events { kind data } }"}}))
        async for raw in ws:
            print(json.loads(raw))

asyncio.run(main())
```

| Subscription | Emits |
|--------------|-------|
| `events(topics)` | Each activity event as it is published. Topics: `device`, `turn`, `knowledge`, `training`, `system`. See [Events Reference](Events-Reference) |
| `telemetry(intervalMs = 200)` | The list of device snapshots every `intervalMs` (minimum 50 ms) |

## Device WebSocket

`/ws/device` is for desk devices, not for admin tools. The first message must be `hello` within 10 seconds with `mic_rate: 16000`, or the server replies `{"type":"error","message":"handshake failed: ..."}` and closes with code 1002. Full format: [Device Protocol](Device-Protocol).

## Regenerating the schema

The schema is generated from the Strawberry types in `server/app/api/`:

```bash
cd server
venv/bin/python -c "from app.api.schema import schema; print(schema.as_str())" > ../docs/schema.graphql
```

Then paste it into [GraphQL Schema](GraphQL-Schema) (`docs/wiki/GraphQL-Schema.md`).

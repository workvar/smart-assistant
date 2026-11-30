# Development Guide

## Repository layout

```
client/                 Raspberry Pi device client
  smart_assistant_client/          app, audio_io, mixer, device, link, leds, cues, config, protocol
  scripts/              install, run, setup-pi, setup_leds
  tests/
server/                 Server
  app/                  Python package (python -m app)
    api/  audio/  device/  dialog/  events/  knowledge/  speech/  training/  wake/  tools/
  admin-ui/             React + TypeScript admin console (Vite)
  personalization/      Profiles package
  scripts/              setup, run, fetch_ollama_model, check_gpu
  tests/
docs/                   Design notes, API reference, schema, this wiki's source (docs/wiki)
```

The code lives in two repositories, cloned side by side:

| Repository | Clone as | Contents |
|------------|----------|----------|
| [workvar/mayaai-server](https://github.com/workvar/mayaai-server) | `server/` | Server, admin console, personalization, `docs/` and this wiki's source |
| [workvar/mayaai-client](https://github.com/workvar/mayaai-client) | `client/` | Device client, with a device-focused wiki |

```bash
mkdir smart-assistant && cd smart-assistant
git clone https://github.com/workvar/mayaai-server.git server
git clone https://github.com/workvar/mayaai-client.git client
```

[workvar/smart-assistant](https://github.com/workvar/smart-assistant) is an umbrella monorepo with both folders and the shared `docs/` at the top level. Paths in this wiki such as `server/app/...` and `client/...` match both layouts.

## Local setup

```bash
cd server && bash scripts/setup.sh            # server venv, models, voices, admin build
cd ../client && ./scripts/install.sh          # client venv
```

Run the server with `./scripts/run.sh` and a client with `./scripts/run.sh --server ws://localhost:8000/ws/device`. The client runs fine on a Mac with its built-in mic and speaker.

### Admin console with hot reload

```bash
cd server/admin-ui
npm install
npm run dev                     # http://localhost:5173/admin/, proxies /graphql and /media to :8000
SMART_ASSISTANT_SERVER=http://192.168.1.20:8000 npm run dev    # proxy to another server
```

`npm run build` writes `admin-ui/dist/`, which the server serves at `/admin/`. `dist/` is not committed; the setup scripts build it.

## Code conventions

- **Small modules.** Each file has one job and stays short; the device session's wake, interruption and training behaviour live in separate mixins (`session_wake.py`, `session_interrupts.py`, `session_training.py`).
- **No blocking on the event loop.** Per-frame audio work is cheap and runs inline. Whisper, TTS rendering, model loading and training run in threads (`asyncio.to_thread`).
- **Everything slow is a cancellable task.** Sessions spawn named tasks (`verify`, `spec`, `turn`, `barge`, `follow_up`) so an interruption can cancel exactly what is in flight.
- **Settings are read live.** Code reads `services.settings.current.<group>.<key>` at the moment it needs a value, so changes apply without restarts.
- **Tunable values belong in `settings.py`** with a label, help text and range; the admin console builds its form from that metadata.
- **Events over logs for behaviour.** Anything an operator might ask "why did it do that?" about should publish an event with the reason.
- **GraphQL for the admin API.** Add types in `api/types.py`, resolvers in the matching `queries.py` or `mutations_*.py`, then regenerate `docs/schema.graphql`.
- Python 3.10+ on the server, 3.9+ compatible syntax on the client (`from __future__ import annotations`).

## Adding a setting

1. Add a field with `opt(default, "Label", "help", min, max)` to the right group in `server/app/settings.py`.
2. Read it where needed via `self.cfg.<group>.<key>` (sessions) or `services.settings.current`.
3. Done: it appears on the Settings page and in the API automatically. Add it to [Settings Reference](Settings-Reference).

## Adding an event

Publish it with `self.emit_turn(turn_id, "kind", **data)` in a session or `services.bus.publish(topic, kind, data)` elsewhere. Add a description in `admin-ui/src/lib/describe.ts` so it shows in the Activity timeline, and document it in [Events Reference](Events-Reference).

## Adding a GraphQL operation

1. Write the resolver in `server/app/api/queries.py` or a `mutations_*.py` mixin; get services with `services(info)`.
2. Add any new types to `api/types.py`.
3. Add the operation string to `admin-ui/src/api/operations.ts` and its TypeScript shape to `api/types.ts`.
4. Add a test in `server/tests/test_api.py`.

## Changing the device protocol

Update `server/app/device/protocol.py`, `client/smart_assistant_client/protocol.py`, the handlers in `client/smart_assistant_client/device.py` and `server/app/device/session.py`, and [Device Protocol](Device-Protocol). Keep old devices working where possible: unknown message types are ignored on both sides.

## Useful tools

| Command | Purpose |
|---------|---------|
| `venv/bin/python -m app.tools.import_samples DIR --kind positive` | Import WAV folders as training samples |
| `curl localhost:8000/health` | Quick health check |
| `http://localhost:8000/graphql` | GraphiQL explorer |
| `./scripts/run.sh --list-devices` (client) | Audio devices |
| `./scripts/run.sh --led-test` (client) | LED colours |

See [Testing](Testing) before sending changes.

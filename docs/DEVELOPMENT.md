# Maya AI: running and developing

Maya has two parts that talk over a WebSocket.

- **server/** runs on a laptop or PC. It does speech-to-text (Whisper), the LLM (Ollama), text-to-speech (Kokoro and Piper) and knowledge lookup (RAG).
- **client/** runs on a Raspberry Pi with a mic and speaker. It does wake-word detection, recording, playback and LED feedback.

Start the server first, then the client.

## Repository layout

| Path | Contents |
|------|----------|
| `server/server.py`, `server/streaming.py` | HTTP endpoints and the `/ws/converse` stream |
| `server/asr.py`, `tts.py`, `streaming_tts.py`, `kokoro_engine.py` | Speech in and out |
| `server/context_index.py` | In-memory vector index for the knowledge text |
| `server/personalization/` | Shared package and `profiles/` (name, wake phrases, quick replies, prompt rules) |
| `server/scripts/` | `setup`, `run`, `fetch_ollama_model` launchers |
| `client/client.py`, `streaming_pipeline.py` | Main loop and server connection |
| `client/wake_word.py`, `interrupt.py` | Wake-word detection and barge-in |
| `client/led_controller.py`, `phrase_cache.py` | LEDs and pre-rendered phrases |
| `client/scripts/` | Install, run, LED, voice and training launchers |
| `docs/superpowers/` | Millie design spec and implementation plan |

## Run the server

```bash
cd server
bash scripts/setup.sh        # venv, deps, Piper, voices (~400 MB), Ollama pull
# edit config.ini
./scripts/run.sh
```

- Ollama must be installed and running. Defaults: chat model `gemma3:4b`, embeddings `nomic-embed-text`. `bash scripts/fetch_ollama_model.sh` pulls both.
- `setup.sh` flags: `--skip-venv`, `--skip-piper`, `--skip-voices`, `--skip-ollama`.
- Default port is 8000 (`[SERVER]` in `config.ini`).

Endpoints:

| Endpoint | Purpose |
|----------|---------|
| `GET /health` | Liveness check |
| `GET /context` | Show the loaded knowledge context |
| `POST /reload` | Re-read the knowledge text without restarting |
| `POST /query` | Text in, text out (fallback) |
| `POST /ask_audio` | WAV upload, transcript and reply WAV (batch) |
| `POST /tts` | Text to speech |
| `WS /ws/converse` | Live full-duplex conversation (preferred) |

## Run the client

```bash
cd client
./scripts/install.sh         # on a Pi, prefer: scripts/setup-pi.sh --skip-autostart
cp config.example.ini config.ini
# set [SERVER] host to the server's IP
./scripts/run.sh
```

Helpers (run from `client/`):

- `venv/bin/python client.py --list-devices` lists audio devices for `device_index`.
- `venv/bin/python client.py --test-tts` tests speech output.
- `scripts/prerender_voices.sh` caches fixed phrases (add `--force`, `--clean` or `--list`).
- `scripts/RGBtest.sh` checks LED wiring.
- `scripts/setup_leds.sh` enables SPI and installs LED libraries.

Full Pi setup is in `client/INSTALL.md`.

## Personalization

Name, wake phrases, quick replies and prompt rules come from a TOML profile in `server/personalization/profiles/`. Pick one with `PERSONA_PROFILE` (default `maya-devi-university`).

```bash
cd server
PYTHONPATH=personalization/src venv/bin/python -m personalization list
PYTHONPATH=personalization/src venv/bin/python -m personalization validate [profile]
PYTHONPATH=personalization/src venv/bin/python -m personalization show [profile]
PYTHONPATH=personalization/src venv/bin/python -m personalization new my-shop --assistant Sam --org "Sam's Shop"
```

The server and client both import the package through their own `persona.py`. The client reads it from `server/personalization/src`, so the Pi needs the whole repository.

## Common tasks

- **Change what Maya knows:** edit the profile's knowledge text, then `curl -X POST localhost:8000/reload`.
- **Wake word:** phrases and the model file name come from the profile (`[wake]` in `profile.toml`). `[WAKE_WORD] model = auto` in `client/config.ini` loads that file from `client/`. Train it with `client/scripts/train_wake_word.sh`, which uses the profile's phrases and writes the profile's `model_file`. Add extra models after `auto`, e.g. `model = auto, ./hello_john.onnx`. Sample folders are gitignored.
- **Change phrases the Pi says:** edit `client/phrases.py` (or the profile), then re-run `prerender_voices.sh`.

## Tests

```bash
cd client
pip install pytest
python -m pytest -q tests
```

Tests stub the profile loader, so they need no TOML files or audio hardware.

## Git hygiene

Ignored on purpose: `venv/`, `voices/`, `voice_cache/`, `wake_word_samples*/`, `models/`, `*.bin`, `*.so`, `*.dylib`, `config.ini`. Do not force-add them. A committed `venv/` once made the history 156 MB.

## Known issues

- Test coverage is minimal: only the client wake-model resolver has tests so far.
- Next planned work is the Millie device plan in `docs/superpowers/plans/`.

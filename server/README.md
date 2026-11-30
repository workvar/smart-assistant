# Smart Assistant server (mayaai-server)

The server does all of the work for every desk device: audio processing, wake word detection, deciding when a visitor has stopped talking, interruptions, speech recognition, knowledge search, the language model, speech synthesis, wake word training and the admin console.

It is a Python 3 FastAPI application (`app/`) with a React admin console (`admin-ui/`) and a shared profile package (`personalization/`).

Full guides: [Server Installation: macOS](https://github.com/workvar/mayaai-server/wiki/Server-Installation-macOS), [Server Installation: Windows](https://github.com/workvar/mayaai-server/wiki/Server-Installation-Windows), [Server Code Reference](https://github.com/workvar/mayaai-server/wiki/Server-Code-Reference).

## System requirements

| Item | Requirement |
|------|-------------|
| OS | macOS 12+ (Intel or Apple Silicon), Windows 10/11 64-bit, or Linux (x86_64, aarch64) |
| CPU / RAM | 4 cores and 8 GB minimum; 8 cores and 16 GB recommended |
| GPU | Optional. NVIDIA with CUDA 12 makes Whisper several times faster |
| Disk | About 8 GB: voices (~400 MB), Whisper model (75 MB to 1.5 GB), Ollama `gemma3:4b` (~3.3 GB) and `nomic-embed-text` (~275 MB), Python packages (~1.5 GB) |
| Python | 3.10 or newer (the current venv is built with 3.14) |
| Node.js | 18 or newer, only to build the admin console |
| Ollama | Installed and running, default `http://localhost:11434` |
| Tools | `curl` (setup), `ffmpeg` optional (MP3/M4A/WebM sample uploads) |
| Network | Inbound TCP 8000 from the devices and admin browsers |

## Get the code

The device client is a separate repository. Clone both side by side; the server's end-to-end test and the docs expect this layout:

```bash
mkdir smart-assistant && cd smart-assistant
git clone https://github.com/workvar/mayaai-server.git server
git clone https://github.com/workvar/mayaai-client.git client
cd server
```

This repository also holds the system documentation in [`docs/`](https://github.com/workvar/mayaai-server/tree/main/docs) and the source of the [wiki](https://github.com/workvar/mayaai-server/wiki) in [`docs/wiki/`](https://github.com/workvar/mayaai-server/tree/main/docs/wiki). Publish the wiki with `bash docs/publish-wiki.sh`.

## Install

macOS / Linux:

```bash
cd server
bash scripts/setup.sh
```

Windows (PowerShell in `server\`):

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
```

The setup script:

1. Recreates `venv/` with the newest Python it finds and installs `requirements.txt`.
2. Installs `openwakeword==0.6.0` with `--no-deps` (its `tflite-runtime` dependency has no wheels for new Pythons; the ONNX backend is used) and downloads its models, including `silero_vad.onnx`.
3. Installs the Piper binary (`/opt/piper` linked into `/usr/local/bin` on macOS/Linux, needs `sudo`; `C:\piper` added to the user PATH on Windows).
4. Downloads voices into `voices/`: Kokoro v1.0 (English), Piper Amy (English fallback), Piper Priyamvada (Hindi).
5. Pulls the Ollama chat and embedding models named in `config.ini`.
6. Builds the admin console into `admin-ui/dist/`.
7. Copies `config.ini.example` to `config.ini` if missing.

Flags: `--skip-venv`, `--skip-piper`, `--skip-voices`, `--skip-ollama` (PowerShell: `-SkipVenv`, `-SkipPiper`, `-SkipVoices`, `-SkipOllama`). Note that a full run deletes and recreates `venv/`.

Ollama models only: `bash scripts/fetch_ollama_model.sh` (or `.ps1` / `.bat`). GPU check on Windows: `.\scripts\check_gpu.ps1`.

## Configure

### `config.ini` (static, read at start)

| Section | Key | Default | Meaning |
|---------|-----|---------|---------|
| `SERVER` | `host` | `0.0.0.0` | Bind address. `0.0.0.0` accepts the LAN |
| | `port` | `8000` | HTTP and WebSocket port |
| | `data_dir` | `data` | Runtime data, relative to `server/` |
| `OLLAMA` | `host`, `port` | `localhost`, `11434` | Ollama address |
| | `model` | `gemma3:4b` | Chat model |
| `RAG` | `embed_model` | `nomic-embed-text` | Embedding model. Missing means keyword search only |
| `CONVERSATION` | `max_history` | `6` | Exchanges remembered per device |
| `WHISPER` | `model_size` | `base.en` | `tiny.en`, `base.en`, `small.en`, `small`, `medium`, ... |
| | `language` | `en` | Blank auto-detects |
| | `device` | `auto` | `auto`, `cpu`, `cuda` |
| | `compute_type` | `int8` | `int8` on CPU, `float16` on GPU |
| `TTS` | `kokoro_model`, `kokoro_voices`, `kokoro_voice` | `voices/kokoro-v1.0.onnx`, `voices/voices-v1.0.bin`, `af_heart` | English voice |
| | `voice_path`, `voice_path_hi` | Piper Amy, Piper Priyamvada | Piper voices |
| `LOGGING` | `level`, `log_file` | `INFO`, blank | Console log level and optional file |

Every key is optional. Paths are relative to `server/`.

### Runtime settings (admin console, no restart)

Wake sensitivity, noise reduction, end-of-speech timing, barge-in, answer length and volume are edited on the **Settings** page and stored in `data/settings.json`. See [Settings Reference](https://github.com/workvar/mayaai-server/wiki/Settings-Reference).

### Environment variables

| Variable | Default | Meaning |
|----------|---------|---------|
| `PERSONA_PROFILE` | `maya-devi-university` | Profile name, folder or `profile.toml` path in `personalization/profiles/` |
| `PERSONA_PROFILES_DIR` | auto-discovered | Folder that holds the profiles |

## Run

```bash
./scripts/run.sh                    # macOS / Linux
./scripts/run.sh --config other.ini
.\scripts\run.ps1                   # Windows (or scripts\run.bat)
venv/bin/python -m app              # what the scripts run
```

The only command-line option is `--config PATH`.

The server accepts connections immediately and loads Whisper and the voices in the background. Check it:

```bash
curl http://localhost:8000/health
# {"ok":true,"version":"2.0.0","asr":true,"tts":true,"devices":0}
```

Open `http://<server-ip>:8000/admin/` for the console.

## Endpoints

| Route | Kind | Purpose |
|-------|------|---------|
| `/` | HTTP | Redirects to `/admin/` |
| `/admin/` | HTTP | Admin console (static build from `admin-ui/dist`) |
| `/graphql` | HTTP + WebSocket | GraphQL queries and mutations (POST), subscriptions (`graphql-transport-ws`), GraphiQL in a browser |
| `/health` | HTTP GET | Liveness and model readiness |
| `/media/samples/{id}.wav` | HTTP GET | Training sample audio |
| `/ws/device` | WebSocket | Device audio link |
| `/docs`, `/openapi.json` | HTTP | FastAPI's generated docs for the plain HTTP routes |

API docs: [API Overview](https://github.com/workvar/mayaai-server/wiki/API-Overview), [GraphQL API](https://github.com/workvar/mayaai-server/wiki/GraphQL-API), [GraphQL Schema](https://github.com/workvar/mayaai-server/wiki/GraphQL-Schema) (also [`docs/schema.graphql`](https://github.com/workvar/mayaai-server/blob/main/docs/schema.graphql)), [Device Protocol](https://github.com/workvar/mayaai-server/wiki/Device-Protocol).

Quick test without a device:

```bash
curl -s http://localhost:8000/graphql -H 'Content-Type: application/json' \
  -d '{"query":"mutation { askText(question: \"What courses do you offer?\") { answer latencyMs } }"}'
```

## Data

`data/` (gitignored) holds everything the assistant has been taught. Back it up.

| Path | Contents |
|------|----------|
| `knowledge.db` | SQLite: `documents` and `chunks` (with embeddings) |
| `wake_samples/` | Training recordings (WAV) and their JSON index |
| `wake_models/<id>/` | Trained models: `.onnx` plus `meta.json` with metrics |
| `settings.json` | Runtime settings |

## Code layout

| Package | Responsibility |
|---------|----------------|
| `app/main.py` | App factory, lifespan (background model loading), static admin hosting, `run()` |
| `app/config.py`, `app/settings.py` | Static `config.ini` and runtime settings with validation metadata |
| `app/services.py` | Long-lived singletons (ASR, TTS, LLM, knowledge, wake registry, event bus) |
| `app/device/` | `/ws/device`, device hub, per-device state machine, endpointing, barge-in, turn runner, playback |
| `app/audio/` | PCM helpers, ring buffer, high-pass, spectral denoiser, Silero VAD, levels |
| `app/wake/` | openWakeWord detector, Whisper verifier, phonetic phrase matching, model registry |
| `app/speech/` | faster-whisper ASR, Kokoro/Piper TTS, sentence splitter, echo guard, text cleanup |
| `app/dialog/` | Ollama client, prompts, conversation memory, interruption classifier, typed questions |
| `app/knowledge/` | SQLite store, extraction (PDF, DOCX, TXT, MD, CSV, HTML), chunker, hybrid retriever |
| `app/training/` | Sample store, quality checks, synthetic voices, augmentation, trainer, background jobs |
| `app/api/` | Strawberry GraphQL schema: queries, mutations, subscriptions |
| `app/events/` | In-process event bus feeding the live console |
| `app/tools/` | CLI helpers, e.g. `python -m app.tools.import_samples` |

More detail, including where to look when something breaks: [Server Code Reference](https://github.com/workvar/mayaai-server/wiki/Server-Code-Reference).

## Tests

```bash
venv/bin/python -m pytest                 # all server tests
venv/bin/python -m pytest tests/test_api.py -k settings
```

Whisper, voices, Ollama, Silero and the wake model are replaced by deterministic fakes (`tests/fakes.py`). `test_client_e2e.py` drives the real device client (from `../client` or `SMART_ASSISTANT_CLIENT_DIR`, skipped if absent) against a live server; `test_training.py` runs a small real training job. See [Testing](https://github.com/workvar/mayaai-server/wiki/Testing).

## Deploy

- Production layout, Windows service (NSSM or Task Scheduler), backups, updates, HTTPS via a reverse proxy: [Deployment and Operations](https://github.com/workvar/mayaai-server/wiki/Deployment-and-Operations).
- GPU recognition: set `[WHISPER] device = cuda`, `compute_type = float16`, and consider `model_size = small.en`.
- Firewall: allow inbound TCP 8000 on the **Private** profile only.
- There is **no authentication**. Keep the server on a trusted LAN.

## Common problems

| Symptom | Fix |
|---------|-----|
| Admin page says "Admin UI not built" | `cd admin-ui && npm install && npm run build`, then reload |
| Console shows Language model down | Start Ollama; check `[OLLAMA] host/port`; `ollama list` shows the model |
| Transcription down on Windows with `device = cuda` | CUDA 12 / cuDNN libraries missing; set `device = cpu`, `compute_type = int8` |
| "No wake model available" on the Live page (`wake_model_missing`), nothing wakes | Train a model on the Wake word page, or activate a built-in model |
| Device cannot connect | Server bound to `0.0.0.0`, firewall allows 8000, device `config.ini` points at the right IP |

More: [Troubleshooting](https://github.com/workvar/mayaai-server/wiki/Troubleshooting).

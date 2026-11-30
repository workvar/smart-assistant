# Smart Assistant (Maya AI)

A self-hosted voice receptionist. A Raspberry Pi with a microphone, a speaker and an LED strip sits at the front desk. A server on the local network (a Mac for testing, a Windows PC with an NVIDIA GPU in production) does all of the listening, thinking and talking. Visitors say "Hello Smart Assistant", ask a question, and hear a short spoken answer drawn from documents you upload.

Everything runs locally: speech recognition (faster-whisper), the language model (Ollama), speech synthesis (Kokoro and Piper) and the knowledge base (SQLite). No cloud account is needed.

**Full documentation:** the [mayaai-server wiki](https://github.com/workvar/mayaai-server/wiki). Its source is in [`docs/wiki/`](docs/wiki/Home.md).

```
 Raspberry Pi 4 (thin client)            Server (macOS / Windows / Linux)
 ┌────────────────────────┐  /ws/device  ┌────────────────────────────────────────┐
 │ mic  -> 32 ms PCM      ├────────────► │ per-device audio pipeline              │
 │ speaker <- PCM         │ ◄────────────┤   denoise, VAD, wake word, endpointing │
 │ LEDs and earcons       │  JSON + PCM  │ device state machine and turn runner   │
 └────────────────────────┘              │   Whisper -> knowledge -> Ollama -> TTS│
                                         │ knowledge base, wake word trainer      │
 Any browser on the LAN      /graphql    │ GraphQL API + admin console (/admin)   │
 ┌────────────────────────┐ ◄──────────► │                                        │
 │ Admin console (React)  │              └────────────────────────────────────────┘
 └────────────────────────┘
```

## Repositories

The two parts live in their own repositories. This umbrella repository (`workvar/smart-assistant`) keeps both side by side with the shared docs.

| Repository | Contents | Wiki |
|------------|----------|------|
| [workvar/mayaai-server](https://github.com/workvar/mayaai-server) | Server, admin console, personalization, system docs | [Full system wiki](https://github.com/workvar/mayaai-server/wiki) |
| [workvar/mayaai-client](https://github.com/workvar/mayaai-client) | Raspberry Pi device client | [Device wiki](https://github.com/workvar/mayaai-client/wiki) |

## Repository layout

| Path | What it is | README |
|------|------------|--------|
| [`server/`](server/) | Python FastAPI server: audio pipeline, wake word, ASR, LLM, TTS, knowledge, training, GraphQL API | [server/README.md](server/README.md) |
| [`server/admin-ui/`](server/admin-ui/) | React + TypeScript admin console, served by the server at `/admin/` | [server/admin-ui/README.md](server/admin-ui/README.md) |
| [`server/personalization/`](server/personalization/) | TOML profiles: assistant name, wake phrases, prompt rules, quick replies, seed knowledge | [server/personalization/README.md](server/personalization/README.md) |
| [`client/`](client/) | Thin device client for the Raspberry Pi: streams the mic, plays audio, drives LEDs | [client/README.md](client/README.md) |
| [`docs/`](docs/) | Architecture, protocol, API, wake word guide, GraphQL schema, wiki source | [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) |

## System requirements (summary)

| Part | Minimum | Recommended |
|------|---------|-------------|
| Server OS | macOS 12+, Windows 10/11 64-bit, or Linux x86_64/aarch64 | Windows 11 with NVIDIA GPU (production), Apple Silicon Mac (testing) |
| Server CPU / RAM | 4 cores, 8 GB RAM | 8+ cores, 16 GB RAM |
| Server GPU | none (CPU works) | NVIDIA GPU, 6 GB+ VRAM, CUDA 12 |
| Server disk | 8 GB free | 15 GB free |
| Server software | Python 3.10+ (tested up to 3.14), Node.js 18+, Ollama, curl | plus ffmpeg (for MP3/M4A/WebM sample uploads) |
| Device | Raspberry Pi 4 (2 GB), Raspberry Pi OS Bookworm, Python 3.9+ | USB speakerphone with echo cancellation, WS2812 LED strip |
| Network | Same LAN, TCP 8000 open on the server, about 0.3 Mbit/s each way per device | Wired Ethernet, DHCP reservation for the server |

Details: [System Requirements](https://github.com/workvar/mayaai-server/wiki/System-Requirements).

## Quick start (everything on one Mac)

```bash
mkdir smart-assistant && cd smart-assistant
git clone https://github.com/workvar/mayaai-server.git server
git clone https://github.com/workvar/mayaai-client.git client

# 1. Server (installs packages, openWakeWord, Piper, voices, Ollama models, admin UI)
cd server
bash scripts/setup.sh
./scripts/run.sh                          # http://localhost:8000/admin/

# 2. Device client, in a second terminal (uses the Mac's mic and speaker)
cd smart-assistant/client
./scripts/install.sh
./scripts/run.sh --server ws://localhost:8000/ws/device
```

Windows server: `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1`, then `scripts\run.ps1`.
Raspberry Pi device: `./scripts/setup-pi.sh`, then set `[SERVER] host` in `client/config.ini`.

> **First run:** no trained wake model ships with the repository. Until you train one on the **Wake word** page of the admin console, either activate the built-in `hey_jarvis` model there and say "Hey Jarvis", or use **Knowledge, Try a question** to test answers by typing. See [Wake Word Training](https://github.com/workvar/mayaai-server/wiki/Wake-Word-Training).

## Running the tests

```bash
cd server && venv/bin/python -m pytest           # server, including a real client end to end
cd client && venv/bin/python -m pytest tests     # device client
cd server/admin-ui && npm test                   # admin console
```

No microphone, GPU or models are needed; the server tests use deterministic fakes.

## Documentation map

| Topic | Where |
|-------|-------|
| Install the server | [macOS](https://github.com/workvar/mayaai-server/wiki/Server-Installation-macOS), [Windows](https://github.com/workvar/mayaai-server/wiki/Server-Installation-Windows) |
| Install a device | [Raspberry Pi](https://github.com/workvar/mayaai-server/wiki/Device-Installation-Raspberry-Pi), [Hardware Guide](https://github.com/workvar/mayaai-server/wiki/Hardware-Guide) |
| Run it in production | [Deployment and Operations](https://github.com/workvar/mayaai-server/wiki/Deployment-and-Operations) |
| How it works | [Architecture](https://github.com/workvar/mayaai-server/wiki/Architecture), [Audio Pipeline](https://github.com/workvar/mayaai-server/wiki/Audio-Pipeline), [Wake Word Detection](https://github.com/workvar/mayaai-server/wiki/Wake-Word-Detection), [Interruptions](https://github.com/workvar/mayaai-server/wiki/Interruptions) |
| APIs | [API Overview](https://github.com/workvar/mayaai-server/wiki/API-Overview), [GraphQL API](https://github.com/workvar/mayaai-server/wiki/GraphQL-API), [GraphQL Schema](https://github.com/workvar/mayaai-server/wiki/GraphQL-Schema), [Device Protocol](https://github.com/workvar/mayaai-server/wiki/Device-Protocol), [Events Reference](https://github.com/workvar/mayaai-server/wiki/Events-Reference) |
| Change or fix the code | [Development Guide](https://github.com/workvar/mayaai-server/wiki/Development-Guide), [Server Code Reference](https://github.com/workvar/mayaai-server/wiki/Server-Code-Reference), [Client Code Reference](https://github.com/workvar/mayaai-server/wiki/Client-Code-Reference), [Admin UI Development](https://github.com/workvar/mayaai-server/wiki/Admin-UI-Development), [Testing](https://github.com/workvar/mayaai-server/wiki/Testing), [Contributing](https://github.com/workvar/mayaai-server/wiki/Contributing) |
| Something is wrong | [Troubleshooting](https://github.com/workvar/mayaai-server/wiki/Troubleshooting), [FAQ](https://github.com/workvar/mayaai-server/wiki/FAQ) |

## Security note

The admin console, the GraphQL API and the device socket have **no authentication** and CORS allows any origin. Run Smart Assistant on a trusted LAN only and never expose port 8000 to the internet. See [Deployment and Operations](https://github.com/workvar/mayaai-server/wiki/Deployment-and-Operations#security).

## Publishing the wiki

Each wiki is a separate git repository. Create the first page once on GitHub (Wiki tab, "Create the first page", save), then run from a machine that can push:

```bash
bash docs/publish-wiki.sh https://github.com/workvar/mayaai-server.wiki.git   # from this repo
cd server && bash docs/publish-wiki.sh                                         # or from a mayaai-server clone
cd client && bash docs/publish-wiki.sh                                         # device wiki, from a mayaai-client clone
```

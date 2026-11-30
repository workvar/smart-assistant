# System Requirements

Smart Assistant has three parts: a **server** that does all the work, one or more **desk devices** that only move audio, and a **browser** for the admin console. This page lists what each needs.

## Server

| Item | Minimum | Recommended |
|------|---------|-------------|
| Operating system | macOS 12+, Windows 10/11 64-bit, Linux x86_64 or aarch64 | Windows 11 (production), Apple Silicon Mac (testing) |
| CPU | 4 cores, AVX2 on x86 | 8 or more cores |
| RAM | 8 GB | 16 GB (Ollama `gemma3:4b` alone uses about 4 to 6 GB) |
| GPU | Not required | NVIDIA, 6 GB VRAM or more, driver with CUDA 12 runtime and cuDNN 9 |
| Disk | 8 GB free | 15 GB free (room for larger Whisper and LLM models, recordings) |
| Python | 3.10 or newer | 3.12 to 3.14 (the reference venv uses 3.14) |
| Node.js | 18 or newer | Current LTS. Only needed to build the admin console |
| Ollama | Current release | Running as a service at boot |
| Other tools | `curl` (setup scripts), `sudo` on macOS/Linux for Piper | `ffmpeg` for MP3/M4A/WebM training uploads |

### What the disk space is for

| Component | Size | Where |
|-----------|------|-------|
| Python packages (faster-whisper, onnxruntime, scikit-learn, ...) | about 1.5 GB | `server/venv/` |
| Voices: Kokoro v1.0, Piper Amy, Piper Priyamvada | about 400 MB | `server/voices/` |
| Whisper model | 75 MB (`tiny.en`) to 1.5 GB (`medium`); `base.en` is about 145 MB | Hugging Face cache, downloaded on first start |
| Ollama chat model `gemma3:4b` | about 3.3 GB | Ollama's model folder |
| Ollama embedding model `nomic-embed-text` | about 275 MB | Ollama's model folder |
| openWakeWord models (includes Silero VAD) | about 50 MB | Inside the venv |
| Runtime data | grows with documents and recordings | `server/data/` |

### Choosing a Whisper model

| Hardware | `[WHISPER]` settings |
|----------|----------------------|
| Laptop or mini PC, CPU only | `model_size = base.en`, `device = cpu`, `compute_type = int8` |
| Apple Silicon | `base.en` or `small.en`, `device = auto`, `compute_type = int8` |
| NVIDIA GPU | `small.en` (or `small` for Hindi), `device = cuda`, `compute_type = float16` |

### Network

| Port | Protocol | Who connects |
|------|----------|--------------|
| 8000 (configurable) | HTTP and WebSocket | Desk devices (`/ws/device`), admin browsers (`/admin/`, `/graphql`) |
| 11434 | HTTP | The server to Ollama, normally on the same machine |

Bandwidth per device: about 256 kbit/s upstream (16 kHz 16-bit mono) and up to 350 kbit/s downstream while speaking. Latency on a LAN is negligible; Wi-Fi with packet loss causes "frames lost" warnings.

The setup scripts need outbound HTTPS to `pypi.org`, `github.com`, `huggingface.co` and `ollama.com`. At runtime the server needs no internet access once Whisper has been downloaded.

## Desk device

| Item | Requirement |
|------|-------------|
| Board | Raspberry Pi 4 Model B, 2 GB or more. A Pi 5 also works. Any Linux or macOS computer for development |
| OS | Raspberry Pi OS Bookworm (64-bit recommended) |
| Python | 3.9 or newer (Bookworm ships 3.11) |
| System packages | `python3-venv python3-dev portaudio19-dev libportaudio2` |
| Storage | 8 GB microSD or larger; the client uses about 200 MB with its venv |
| Microphone and speaker | USB speakerphone with hardware echo cancellation (best), or a USB mic plus a powered speaker |
| LED strip (optional) | WS2812 / NeoPixel on SPI, GPIO 10. More than about 5 LEDs needs a separate 5 V supply with a shared ground |
| Power | Official 5 V 3 A USB-C supply |
| Network | Wired Ethernet, or 5 GHz Wi-Fi with a strong signal |

See [Hardware Guide](Hardware-Guide) for specific parts and placement.

## Admin console

Any current Chrome, Edge, Firefox or Safari on the same network. Recording training samples in the browser needs `https://` or `localhost` (a browser rule), so use the server machine itself, a device recording, file uploads, or an HTTPS reverse proxy (see [Deployment and Operations](Deployment-and-Operations#https)).

## Development machine

Everything above for the server, plus `git`. Running all three test suites needs no microphone, GPU or models: the server tests use fakes. See [Development Guide](Development-Guide) and [Testing](Testing).

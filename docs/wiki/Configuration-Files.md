# Configuration Files

The assistant has two kinds of configuration:

- **Configuration files** (`config.ini`), read once at start. They say where things are: addresses, model names, file paths. Changing them needs a restart.
- **Runtime settings**, edited live in the admin console and stored in `server/data/settings.json`. They control behaviour: sensitivity, timings, noise reduction, answer length. See [Settings Reference](Settings-Reference).

Both `config.ini` files are gitignored. Each folder ships a `config.example.ini` / `config.ini.example` to copy from. Every key is optional.

## Server `config.ini`

| Section | Key | Default | Meaning |
|---------|-----|---------|---------|
| `[SERVER]` | `host` | `0.0.0.0` | Address to listen on. `0.0.0.0` accepts the LAN |
| | `port` | `8000` | Port for the device socket, the API and the admin console |
| | `data_dir` | `data` | Knowledge base, samples, models and settings (relative to `server/`) |
| `[OLLAMA]` | `host` | `localhost` | Machine running Ollama |
| | `port` | `11434` | Ollama port |
| | `model` | `gemma3:4b` | Chat model (as shown by `ollama list`) |
| `[RAG]` | `embed_model` | `nomic-embed-text` | Embedding model for knowledge search. Missing model means keyword search only |
| `[CONVERSATION]` | `max_history` | `6` | Exchanges remembered per device |
| `[WHISPER]` | `model_size` | `base.en` | `tiny.en`, `base.en`, `small.en`, `medium.en`, or multilingual `small` / `medium` |
| | `language` | `en` | Pin the language. Blank auto-detects (English and Hindi accepted) |
| | `device` | `auto` | `auto`, `cpu` or `cuda` |
| | `compute_type` | `int8` | `int8` on CPU; `float16` or `int8_float16` on a GPU |
| `[TTS]` | `kokoro_model` | `voices/kokoro-v1.0.onnx` | Kokoro English model |
| | `kokoro_voices` | `voices/voices-v1.0.bin` | Kokoro voice pack |
| | `kokoro_voice` | `af_heart` | Voice id, e.g. `af_bella`, `am_michael`, `bf_emma` |
| | `voice_path` | `voices/en_US-amy-medium.onnx` | Piper English fallback |
| | `voice_path_hi` | `voices/hi_IN-priyamvada-medium.onnx` | Piper Hindi voice |
| `[LOGGING]` | `level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| | `log_file` | blank | Also log to this file |

Choose the personalization profile with the environment variable `PERSONA_PROFILE` (default `maya-devi-university`). See [Personalization Profiles](Personalization-Profiles).

## Device `config.ini`

| Section | Key | Default | Meaning |
|---------|-----|---------|---------|
| `[SERVER]` | `host` | `localhost` | Server address |
| | `port` | `8000` | Server port |
| | `tls` | `false` | Use `wss://` (when the server is behind an HTTPS proxy) |
| | `url` | built from the above | Full URL, overrides host, port and tls |
| `[DEVICE]` | `id` | the hostname | Name shown in the admin console |
| `[AUDIO]` | `device_index` | `-1` | Microphone; `-1` is the system default |
| | `output_device_index` | `-1` | Speaker; `-1` is the system default |
| | `mic_gain` | `1.0` | Software gain; prefer setting the level in `alsamixer` |
| `[LED]` | `enabled` | `true` | Drive the LED strip |
| | `num_pixels` | `8` | LED count, or `auto` for 300 |
| | `brightness` | `0.3` | 0 to 1 |
| `[LOGGING]` | `level` | `INFO` | |

Command-line flags override the file: `--server ws://host:8000/ws/device`, `--config path.ini`.

## Files under `server/data/`

| Path | Contents |
|------|----------|
| `settings.json` | Runtime settings |
| `knowledge.db` | SQLite knowledge base (documents, passages, embeddings) |
| `wake_samples/positive`, `negative`, `background` | Training recordings (16 kHz WAV) |
| `wake_samples/index.json` | Sample metadata and quality reports |
| `wake_models/<id>/` | Trained models (`.onnx`) and `meta.json` with test results |

Back up this folder to keep everything you have taught the assistant. See [Deployment and Operations](Deployment-and-Operations#backups).

# Smart Assistant: running and developing

Smart Assistant has two parts joined by one WebSocket, each in its own repository: [mayaai-server](https://github.com/workvar/mayaai-server) (cloned as `server/`) and [mayaai-client](https://github.com/workvar/mayaai-client) (cloned as `client/`).

- **server/** runs on a Mac (testing) or a Windows PC (production). It does all
  the work: wake word, noise reduction, voice activity, end of speech,
  interruptions, speech recognition (Whisper), the LLM (Ollama), speech
  synthesis (Kokoro and Piper), knowledge search, and the admin UI.
- **client/** runs on a Raspberry Pi 4. It streams the microphone, plays what it
  is told to play and drives the LEDs. Nothing else.

Each part has its own README: [server](https://github.com/workvar/mayaai-server/blob/main/README.md), [client](https://github.com/workvar/mayaai-client/blob/main/README.md), [admin UI](https://github.com/workvar/mayaai-server/blob/main/admin-ui/README.md), [personalization](https://github.com/workvar/mayaai-server/blob/main/personalization/README.md). Read [ARCHITECTURE.md](ARCHITECTURE.md) for how it fits together and
[PROTOCOL.md](PROTOCOL.md) for the wire format. The full user and developer
guide is the GitHub wiki, whose source is in [wiki/](wiki/Home.md); publish it
with `bash docs/publish-wiki.sh`. The admin GraphQL API is in
[API.md](API.md) and the wake word guide in [WAKE_WORD.md](WAKE_WORD.md).

## Run the server

```bash
cd server
bash scripts/setup.sh          # Windows: powershell -File scripts\setup.ps1
# edit config.ini (created from config.ini.example)
./scripts/run.sh               # Windows: scripts\run.ps1
```

Then open `http://<server-ip>:8000/admin/`.

- Ollama must be running. `bash scripts/fetch_ollama_model.sh` pulls the chat
  model (`gemma3:4b`) and the embedding model (`nomic-embed-text`).
- Setup installs Python packages, openWakeWord and its models, Piper, the voices
  (about 400 MB) and builds the admin UI (needs Node 18 or newer). Flags:
  `--skip-venv`, `--skip-piper`, `--skip-voices`, `--skip-ollama`.
- The server starts accepting connections immediately and loads Whisper and the
  voices in the background; the admin UI shows when each is ready.
- On the Windows production server with an NVIDIA GPU, set `[WHISPER] device = cuda`
  and `compute_type = float16` for much faster recognition.

## Run the device client

```bash
cd client
./scripts/setup-pi.sh          # on the Pi: install, LEDs, start on boot
# or just ./scripts/install.sh, then:
nano config.ini                # set [SERVER] host to the server's IP
./scripts/run.sh
```

Helpers: `./scripts/run.sh --list-devices`, `./scripts/run.sh --led-test`,
`./scripts/run.sh --server ws://192.168.1.20:8000/ws/device`.
Full Pi notes are in [client/INSTALL.md](https://github.com/workvar/mayaai-client/blob/main/INSTALL.md).

You can run the client on the Mac next to the server for testing; it uses the
Mac's microphone and speaker.

## Repository layout

| Path | Contents |
|------|----------|
| `server/app/main.py` | App factory, startup, admin UI hosting |
| `server/app/device/` | `/ws/device` endpoint, per-device state machine, turn runner, endpointing, barge-in |
| `server/app/audio/` | Ring buffer, high-pass filter, noise reduction, Silero VAD, levels |
| `server/app/wake/` | openWakeWord detector, speech verification, phrase matching, model registry |
| `server/app/speech/` | Whisper ASR, Kokoro/Piper TTS, sentence splitting, echo guard |
| `server/app/dialog/` | Ollama client, prompts, memory, interruption classifier |
| `server/app/knowledge/` | SQLite documents, PDF/text extraction, chunking, hybrid search |
| `server/app/training/` | Sample store, quality checks, synthesis, augmentation, trainer, jobs |
| `server/app/api/` | GraphQL schema (queries, mutations, subscriptions) |
| `server/admin-ui/` | React + TypeScript admin UI (Vite) |
| `server/personalization/` | Profiles: name, wake phrases, prompt rules, quick replies |
| `client/smart_assistant_client/` | Thin device: audio I/O, mixer, link, LEDs, earcons |
| `server/data/` | Runtime data (gitignored): `knowledge.db`, `wake_samples/`, `wake_models/`, `settings.json` |

## Personalization

Name, wake phrases, quick replies and prompt rules come from a TOML profile in
`server/personalization/profiles/`. Choose one with `PERSONA_PROFILE`
(default `maya-devi-university`). The profile's knowledge file is imported into
the knowledge base the first time the server starts with an empty database;
after that, manage knowledge in the admin UI.

## Admin UI development

```bash
cd server/admin-ui
npm install
npm run dev        # http://localhost:5173/admin/ proxied to the server on :8000
npm test           # Vitest + Testing Library
npm run build      # production build served by the server at /admin/
```

Set `SMART_ASSISTANT_SERVER=http://192.168.1.20:8000 npm run dev` to proxy to another machine.
Browsers only allow microphone recording on `https` or `localhost`, so in-browser
sample recording works on the server machine itself; elsewhere, record on the
device or upload files.

## Tests

```bash
cd server && venv/bin/python -m pytest       # server, incl. a real device client end to end
cd client && venv/bin/python -m pytest tests # device client
cd server/admin-ui && npm test               # admin UI
```

The server tests use deterministic fakes for Whisper, the voices and Ollama, and
script whole conversations as audio: wake word, follow-ups, stop commands,
barge-in while speaking and adding words while the assistant thinks. One test drives the
real `client/smart_assistant_client` against a live server. `tests/test_training.py`
trains a real (small) wake model through openWakeWord's feature extractor.

## Common tasks

- **Change what the assistant knows:** Knowledge page; upload files, write notes, try a question.
- **Wake word too sensitive or too deaf:** Settings, Wake word group. Better:
  record more samples and retrain (see [WAKE_WORD.md](WAKE_WORD.md)).
- **Import old recordings:** `venv/bin/python -m app.tools.import_samples <folder of WAV files> --kind positive`.
- **Answers too long:** Settings, Answers, Max words.

## Git hygiene

Ignored on purpose: `venv/`, `voices/`, `server/data/`, `wake_word_samples*/`,
`node_modules/`, `dist/`, `*.bin`, `config.ini`. Do not force-add them.

The old Millie plan in `docs/superpowers/` is kept for history; this v2
architecture supersedes it.

# Maya AI server code

## How to run

One-shot setup (Linux / macOS):
```bash
cd server
bash scripts/setup.sh
# edit config.ini and college_context.txt
./scripts/run.sh
```

One-shot setup (Windows):
```powershell
cd server
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
# edit config.ini and college_context.txt
.\scripts\run.ps1
```

`setup.sh` / `setup.ps1` handle everything: Python venv + deps, Piper TTS
binary, voice model downloads (~400 MB), and the Ollama model pull.
Skip any stage with `--skip-venv`, `--skip-piper`, `--skip-voices`,
`--skip-ollama` (PowerShell uses `-SkipVenv` etc.).

## Endpoints
- `POST /query`        — text → text (legacy / fallback)
- `POST /ask_audio`    — WAV upload → transcript + reply WAV (batch)
- `WS  /ws/converse`   — full-duplex live stream (preferred)
  - Pi sends: `{"type":"start"}`, raw int16 PCM @ 16 kHz, then `{"type":"end_of_speech"}`
  - Server returns: `{"type":"transcript",...}`, `{"type":"audio_start","sample_rate":22050}`,
    binary PCM chunks, `{"type":"audio_end","response":"..."}`. TTS streams
    sentence-by-sentence as Ollama generates, so playback starts within a
    few hundred ms of `end_of_speech`.
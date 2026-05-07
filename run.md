# Maya AI server code

## How to run
```bash
cd server && chmod +x install.sh && ./install.sh
# edit config.ini and college_context.txt
source venv/bin/activate && python server.py
```

## Endpoints
- `POST /query`        — text → text (legacy / fallback)
- `POST /ask_audio`    — WAV upload → transcript + reply WAV (batch)
- `WS  /ws/converse`   — full-duplex live stream (preferred)
  - Pi sends: `{"type":"start"}`, raw int16 PCM @ 16 kHz, then `{"type":"end_of_speech"}`
  - Server returns: `{"type":"transcript",...}`, `{"type":"audio_start","sample_rate":22050}`,
    binary PCM chunks, `{"type":"audio_end","response":"..."}`. TTS streams
    sentence-by-sentence as Ollama generates, so playback starts within a
    few hundred ms of `end_of_speech`.
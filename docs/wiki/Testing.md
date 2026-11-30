# Testing

Three suites, all fast and runnable without audio hardware, models or a GPU.

```bash
cd server && venv/bin/python -m pytest          # about 55 tests, under a minute
cd client && venv/bin/python -m pytest tests    # about 13 tests, under 1 s
cd server/admin-ui && npm test                  # about 15 tests, a few seconds
cd server/admin-ui && npm run typecheck
```

## Server

| File | Covers |
|------|--------|
| `test_device_flow.py` | Whole conversations over `/ws/device` with a scripted device: handshake, wake, verify, listen, answer, follow-up, wake rejection, stop command, barge-in while speaking, adding words while thinking |
| `test_client_e2e.py` | The real `client/smart_assistant_client` (link, device, mixer) against a live uvicorn server, with simulated mic and speaker |
| `test_api.py` | GraphQL: status, settings validation, notes, uploads (good and unsupported files), retrieval and pinned notes in the prompt, sample upload and quality, overrides, recording on a device, wake model activation |
| `test_audio_units.py` | Ring buffer, spectral denoiser (noise drops by more than 6 dB, speech survives, transparent at zero strength), endpointer events, wake-tail handling, barge-in versus echo |
| `test_dialog_units.py` | Wake phrase matching and stripping, sentence splitting, stop and repeat detection, relation classification, prompt notes, echo guard, memory reset, chunking, extraction, settings persistence, sample quality |
| `test_training.py` | A real small training run through openWakeWord's feature extractor; checks the exported ONNX loads in openWakeWord and scores the phrase above other sounds |

### How the conversation tests work

`tests/fakes.py` replaces Whisper, the voices, Ollama, Silero and the wake model with deterministic fakes. Speech is simulated with tones, and **the tone's amplitude decides what the fake recogniser hears**: amplitude 9000 is "hello smart assistant", 5000 is "what are the hostel fees", 6000 is "and what about the library", 7000 is "stop". A test scripts a conversation as audio:

```python
dev.send(tone(WAKE_AMP, 0.6))     # "hello smart assistant"
dev.wait_for("state", "listening")
dev.send(silence(0.3))
dev.send(tone(5000, 1.2))          # "what are the hostel fees"
dev.send(silence(0.8))
dev.wait_for("state", "speaking")
```

`FakeDevice` in `conftest.py` speaks the device protocol, collects messages and reports `drained` after `play_end` like the Pi does.

`test_client_e2e.py` needs the client repository at `../client` (or `SMART_ASSISTANT_CLIENT_DIR=/path/to/client`); without it the test is skipped.

## Client

`test_mixer.py` checks the playback logic: start and drained reporting, no drained before `play_end`, stale streams dropped, stop with fade, ducking ramps, earcons. `test_device.py` checks command handling, ping/pong, LED flashes, disconnect, protocol framing and config parsing.

## Admin console

Vitest with Testing Library: WAV encoding and resampling, event descriptions and timeline grouping, the GraphQL client (errors and the multipart upload format), and components (state orb, pipeline, sample verdict, settings fields).

## Manual checks before a release

1. `curl /health` shows `asr` and `tts` true.
2. Wake from 1 m and 3 m; check the Live page for rejections.
3. Ask a question covered by a pinned note and one covered by a document.
4. Interrupt a long answer with a related question and with "stop".
5. Speak again while the assistant is thinking.
6. Pull the network cable on the Pi: it turns red and recovers on its own.
7. Record a sample on the device and train a model.

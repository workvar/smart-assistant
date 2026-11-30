# Changelog

## 2.0.0: thin device

The product and the assistant are now both called **Smart Assistant**, with the wake phrase "Hello Smart Assistant". Packages, services and logs were renamed to match (`smart_assistant_client`, `smart-assistant-client.service`, `smart_assistant.*` loggers). Train a new wake model for the new phrase.

A redesign around one idea: the Raspberry Pi moves audio and shows state, the server decides everything.

**Device**
- New `client/smart_assistant_client` package replaces `client.py` and about thirty supporting modules. No Whisper, Piper, wake word or VAD on the Pi.
- Persistent WebSocket with reconnect, heartbeat watchdog and stats.
- Callback-mode audio with a mixer that supports stream ids, fades, ducking, volume and local earcons.
- LED patterns for every state; `--led-test` and `--list-devices`.

**Server**
- New `server/app` package replaces `server.py` and `/ws/converse`.
- Per-device audio pipeline: ring buffers, high-pass, streaming spectral noise reduction, Silero VAD, levels.
- Two-stage wake word on the server: openWakeWord with VAD gate, voting and refractory period, then Whisper verification with phonetic matching and echo rejection.
- Endpointing with adaptive silence for unfinished phrases and speculative transcription.
- Barge-in on any speech with echo-level measurement, ducking and echo-guard confirmation; interruption while thinking (merge or correct); stop, repeat, related and new-topic classification.
- Clear states (`idle`, `waking`, `listening`, `thinking`, `speaking`, `follow_up`, `training`) and a detailed event stream.
- Knowledge base in SQLite with PDF, Word, text and note ingestion, hybrid retrieval and pinned notes.
- Wake word sample collection from the device, browser or files with instant quality grading, and in-app training with evaluation and one-click activation.
- Runtime settings with validation, persisted to `settings.json`.
- GraphQL API with subscriptions.
- React and TypeScript admin console: Live, Knowledge, Wake word, Settings.
- Test suites for server, client and admin console, including end-to-end conversations and a real training run.

**Removed**
- Batch `/ask_audio`, `/query` and `/tts` endpoints, DJ mode, YouTube music and easter eggs.
- Client-side speech recognition, TTS, wake word, interrupt and voice cache.

## 1.x

The original design: wake word, recording and voice activity on the Pi, per-turn WebSocket to the server for recognition, LLM and speech. See the repository history.

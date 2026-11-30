# Server Code Reference

A map of `server/app/` for people who need to change or fix the server. Read [Architecture](Architecture) first for the big picture.

## Start-up

| Step | Code |
|------|------|
| `python -m app [--config PATH]` | `app/__main__.py` calls `main.run()` |
| Read `config.ini` | `config.load_config()` returns a frozen `Config` |
| Logging | `logging_setup.setup_logging()` (console plus optional `log_file`) |
| Build singletons | `services.build_services()`: profile, `EventBus`, `SettingsStore`, `AsrService`, `TtsService`, `OllamaClient`, `KnowledgeService`, `WakeModelRegistry`, `WakeVerifier` |
| FastAPI lifespan | `main.create_app()`: adds `DeviceHub`, `SampleStore`, `TrainingManager`, starts the Ollama client, seeds knowledge from the profile, then loads Whisper and the voices in a background task (`_load_models`) |
| Routes | `/ws/device` (`device/ws.py`), `/graphql` (`api/schema.py`), `/health`, `/media/samples/{id}.wav`, `/admin` (`_mount_admin`) |

`create_app(config, services, load_models)` takes injected services, which is how the tests swap in fakes.

## One voice request, by function

1. `device/ws.py: device_socket` accepts the socket, waits for `hello`, creates a `DeviceSession`, registers it in `DeviceHub`, starts a heartbeat.
2. Every binary frame goes to `DeviceSession.on_audio`, then `AudioPipeline.push` (`device/pipeline.py`), which yields 32 ms `Frame`s with raw, filtered and denoised audio, a VAD probability and levels.
3. `DeviceSession._on_frame` routes the frame by state: the wake detector (`wake/detector.py`) in `idle`/`follow_up`/`thinking`/`speaking`, the endpointer (`device/capture.py`) in `waking`/`listening`, the barge-in detector (`device/barge_in.py`) in `speaking`.
4. A wake hit calls `WakeMixin._on_wake` (`device/session_wake.py`), which starts listening at once and runs `WakeVerifier` (`wake/verifier.py`) in parallel. A failed check quietly returns to the previous state.
5. `UtteranceCapture` emits `SPEECH_START`, `PAUSE` (triggers speculative ASR in `_speculate`), and `END`/`TOO_LONG`/`NO_SPEECH`.
6. `_end_capture` switches to `thinking` and spawns `_handle`: transcribe (`speech/asr.py`), then `device/utterance.py: plan_for` decides `answer`, `quick`, `stop`, `repeat`, `unclear` or `ignore`.
7. `TurnRunner.answer` (`device/turn.py`): `KnowledgeService.context_for`, `dialog/prompts.build_messages`, `OllamaClient.stream_chat`, `SentenceSplitter`, `TtsService.render`, then `Playback.write` in 80 ms chunks through `DeviceLink`.
8. `_finish_turn` stores the exchange in `ConversationMemory` and enters `follow_up`; a timer returns to `idle`.

Interruptions branch off in `device/session_interrupts.py` (`_check_barge_in`, `_barge_in_by_wake`, `_interrupt_thinking`) and `dialog/interrupts.py` (`command_of`, `relation`, `merge_while_thinking`).

## Packages

### `app/device/`: connections and the state machine

| Module | Key items |
|--------|-----------|
| `ws.py` | `/ws/device` endpoint, `HEARTBEAT_S = 5`, closes after 15 s of silence, `HELLO_TIMEOUT_S = 10` |
| `link.py` | `DeviceLink`: one writer task; control JSON always drains before audio; `drop_audio()` after interruptions |
| `protocol.py` | `parse_mic`, `pack_audio`, `pack_mic`, `msg()`; frame bytes `0x01` mic, `0x02` audio |
| `hub.py` | `DeviceHub`: connected sessions by id, `resolve(device_id)` (first device when omitted), `refresh_detectors()` |
| `session.py` | `DeviceSession`: states, frame routing, listening, the turn, follow-up, `snapshot()` for the API |
| `session_wake.py` | `WakeMixin`: load the active model in a thread, two-stage wake handling |
| `session_interrupts.py` | `InterruptMixin`: barge-in while speaking, speech while thinking |
| `session_training.py` | `TrainingMixin`: record a sample with beeps and LED feedback |
| `states.py` | `State` enum and `WAKE_ARMED` |
| `pipeline.py` | `AudioPipeline`, `Frame`; ring buffers, front end, VAD, level meter, dropped-frame counter |
| `capture.py` | `UtteranceCapture`, `CaptureEvent`: endpointing with extended silence after unfinished phrases |
| `barge_in.py` | `BargeInDetector`: sustained speech above the echo floor |
| `playback.py` | `Playback`, `Stream`: stream ids, pacing, `drained`/`stopped` reports from the Pi |
| `recorder.py` | `SampleRecorder`: speech-triggered or fixed-length sample capture |
| `turn.py` | `TurnRunner`, `TurnResult` (`heard_text()` for interruptions) |
| `utterance.py` | `Origin`, `Plan`, `strip_wake_phrase`, `plan_for` |

### `app/audio/`: signal processing

| Module | Key items |
|--------|-----------|
| `pcm.py` | `SAMPLE_RATE = 16000`, `FRAME_SAMPLES = 512`, conversions, `dbfs`, WAV encode/decode, `resample`, `decode_audio_file` (ffmpeg fallback) |
| `ring_buffer.py` | `RingBuffer` addressed by absolute sample index (12 s history) |
| `filters.py` | `HighPass` |
| `spectral_denoiser.py` | `SpectralDenoiser`: streaming Wiener filter with a tracked noise floor |
| `denoise.py` | `FrontEnd`, `make_denoiser` (`none`, `spectral`, `rnnoise`) |
| `vad.py` | `SileroVAD` (v4 and v5 ONNX exports, found inside openWakeWord), `EnergyVAD` fallback |
| `levels.py` | `LevelMeter`: level and noise floor in dBFS |

### `app/wake/`: wake word

| Module | Key items |
|--------|-----------|
| `detector.py` | `WakeDetector`: openWakeWord with VAD gate, N-of-M voting, refractory period, speaking boost; `last_scores` |
| `verifier.py` | `WakeVerifier`: Whisper (no prompt) on the 2 s of raw audio before the hit, phonetic match, echo rejection; trusts the detector while Whisper is still loading |
| `phrase_match.py` | `normalize`, `phonetic`, `match_score`, `contains_phrase`, `wake_prefix_words` |
| `registry.py` | `WakeModelRegistry`: `trained` (`data/wake_models/<id>/`), `profile` (file named in the profile), `builtin` (`hey_jarvis`, `alexa`, `hey_mycroft`); `resolve()` picks active, else newest trained, else profile |
| `rechunk.py` | `Rechunker`: regroup frames to the model's block size |

### `app/speech/`: recognition and synthesis

| Module | Key items |
|--------|-----------|
| `asr.py` | `AsrService` (faster-whisper, one model shared by all devices, `atranscribe` in a thread), `ready`/`error` |
| `tts.py` | `TtsService`: `render(text)` to int16 PCM at `sample_rate` (22050 Hz), Kokoro for English, Piper for Devanagari |
| `engines/kokoro_engine.py`, `engines/streaming_tts.py` | Engine loading and streaming synthesis |
| `sentences.py` | `SentenceSplitter`: token stream to speakable sentences |
| `echo_guard.py` | `EchoGuard`: is this transcript the assistant's own recent words? |
| `text_cleaner.py`, `text_corrector.py` | Strip markdown before TTS; fix common Whisper mistakes |

### `app/dialog/`: language model and conversation

| Module | Key items |
|--------|-----------|
| `llm.py` | `OllamaClient`: `stream_chat`, `embed`, `healthy()`, `warm_up()`, `embeddings_ok`; raises `LlmError` |
| `prompts.py` | `system_message`, `build_messages`, `llm_options`, `InterruptNote` |
| `history.py` | `ConversationMemory`: last N exchanges, cleared after `device.session_reset_s` of quiet |
| `interrupts.py` | `command_of` (stop, repeat), `relation` (related or new topic: embeddings plus cue words), `merge_while_thinking` |
| `text_ask.py` | `ask_text`: a typed question through the same knowledge and prompt (used by `askText`) |

### `app/knowledge/`: documents and retrieval

| Module | Key items |
|--------|-----------|
| `db.py` | `Database`: one SQLite connection in WAL mode; `documents` and `chunks` tables (see [Data and Storage](Data-and-Storage)) |
| `store.py` | `DocumentStore`: CRUD, chunks, embeddings |
| `extract.py` | `extract_text`: PDF (pypdf), DOCX (python-docx), text, Markdown, CSV, HTML; 25 MB limit; `ExtractError` |
| `chunker.py` | `chunk_text` |
| `retriever.py` | `Retriever`: cosine similarity plus TF-IDF keyword overlap |
| `service.py` | `KnowledgeService`: `add_file`, `add_note`, `update`, `delete`, `reindex_all`, `context_for`, `seed_from_profile` |

### `app/training/`: wake word training

| Module | Key items |
|--------|-----------|
| `samples.py` | `SampleStore`: WAV files plus a JSON index in `data/wake_samples/`; kinds `positive`, `negative`, `background` |
| `quality.py` | `measure`, `assess`: length, level, clipping, SNR, speech present |
| `intake.py` | `intake()`: grade a new sample (plus Whisper phrase check for speech kinds) and store it |
| `synth.py` | `english_voices`, `render_many`: Kokoro voices saying positives and negatives |
| `negatives.py` | `near_miss_phrases` from the profile's confusables, noise clips |
| `augment.py` | Gain, time shift, speed, synthetic room reverb, background mixing |
| `features.py` | openWakeWord embedding features |
| `classifier.py` | `fit`, `evaluate`, `export_onnx` |
| `trainer.py` | `run()`: the whole blocking pipeline |
| `jobs.py` | `TrainingManager`: one background job at a time, progress events on topic `training` |

### Other

| Module | Key items |
|--------|-----------|
| `api/` | Strawberry schema: `queries.py`, `mutations_knowledge.py`, `mutations_training.py`, `mutations_device.py`, `subscriptions.py`, `types.py`, `convert.py`, `context.py` |
| `events/bus.py` | `EventBus`: keeps the last 500 events, per-subscriber queues of 1000, topics filter |
| `settings.py` | Runtime settings dataclasses with UI metadata, `SettingsStore.update()` validates on a copy first |
| `services.py` | `Services` container plus profile helpers (`phrase`, `quick_reply`, `system_rules`, `context_block`) |
| `tools/import_samples.py` | `python -m app.tools.import_samples <folder> --kind positive` |

## Where to look when something breaks

| Symptom | Start here |
|---------|------------|
| Device never connects or keeps reconnecting | `device/ws.py` (handshake, heartbeat), server log `smart_assistant.device`, firewall |
| Nothing wakes | `wake_model_missing` / `wake_model_error` events; `wake/registry.py: resolve`; Settings, Wake word |
| Wakes, then "rejected" | `wake_rejected` event data (`heard`, `score`, `reason`); `wake/verifier.py`, `phrase_match.py`; `verify_min_score` |
| Cuts the visitor off, or waits too long | `device/capture.py`; Settings, Listening |
| Answers with silence or "I can't reach my knowledge" | `llm_error` event; `dialog/llm.py`; is Ollama up? |
| Answers are wrong | Knowledge page "Try a question" (`dialog/text_ask.py`), `knowledge/retriever.py`, the profile's `system_rules` |
| Interrupts itself | `device/barge_in.py`, `speech/echo_guard.py`, Settings, Interruptions |
| Audio gaps while speaking | `device/turn.py` producer queue, TTS speed (`tts_first_audio` timing), network |
| Training fails | `training` events, `training/trainer.py`, the job's `error` field in `trainingJobs` |
| Upload rejected | The per-file `error` from `knowledge/extract.py` or `training/quality.py` |

Turn on `[LOGGING] level = DEBUG` and watch the Live page timeline; every turn event carries the data that explains its decision. See [Events Reference](Events-Reference) and [Troubleshooting](Troubleshooting).

## Extending

See [Development Guide](Development-Guide) for adding a setting, an event, a GraphQL operation or a protocol message.

# Troubleshooting

Start with the **Live** page of the admin console: most problems show up there as an event with a reason.

## Device

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Solid red LED | Cannot reach the server | Check `[SERVER] host`, that the server runs (`curl http://<server>:8000/health`), and the server firewall. `journalctl -u smart-assistant-client -f` shows the error |
| Red, then fine, then red again | Wi-Fi drops or the server sleeps | Use Ethernet; disable sleep on the server |
| "audio frames lost" on the Live page | Network congestion | Wired network or 5 GHz Wi-Fi |
| No sound | Wrong output device or volume 0 | `./scripts/run.sh --list-devices`, set `output_device_index`; check Settings, Device, Speaker volume; test with Speaker test on the Live page |
| Mic level stays at -100 dB | Wrong input device or muted | Set `device_index`; `alsamixer`, F4, unmute capture |
| Crackling playback | Under-voltage or overloaded Pi | Official power supply; `vcgencmd get_throttled` should print `0x0` |
| LEDs dark | SPI off or wiring | `./scripts/setup_leds.sh`, reboot, `./scripts/run.sh --led-test`; data on pin 19 |

## Wake word

| Symptom | Look for | Fix |
|---------|----------|-----|
| Never wakes | No `wake_detected` events | Is a model active (Wake word page)? Train one. Is the mic level moving? |
| Wakes, then nothing | `wake_rejected: phrase not heard` | Whisper hears something else. Check what it heard; lower `wake.verify_min_score` slightly or retrain with clearer takes |
| Wakes by itself | `wake_rejected` with chatter, or turns starting without anyone calling | Record that chatter as other speech and room sound; retrain; raise `wake.threshold` |
| Wakes from its own voice | `wake_rejected: echo of the assistant's own speech` is normal; real self-wakes mean echo is loud | Lower volume, raise `wake.speaking_boost` |
| "No wake model available" | | Train one or pick a built-in on the Wake word page |

## Listening and answering

| Symptom | Fix |
|---------|-----|
| Cuts people off | Raise `listen.end_silence_ms` |
| Waits too long after people finish | Lower `listen.end_silence_ms`; check the room noise floor (noise keeps the voice detector on) and turn noise reduction strength up |
| Wrong words in transcripts | Larger Whisper model (`small.en`), GPU, add names to the profile's `[asr] initial_prompt` |
| "Sorry, I can't reach my knowledge right now" | Ollama is not running or the model is not pulled: `ollama list`, `ollama pull gemma3:4b` |
| Answers "I can't help with that" to covered questions | Use Try a question on the Knowledge page to see which passages are found; rewrite or pin the fact; install the embedding model and re-index |
| Answers too long or too short | Settings, Answers, Max words |
| Slow answers | GPU for Whisper; a smaller chat model; fewer pinned notes; check `llm_first_token` timing on the Live page |

## Interruptions

| Symptom | Fix |
|---------|-----|
| The assistant interrupts itself | Raise `barge_in.echo_margin_db` (9 to 12), lower volume, separate speaker and mic, or use an echo-cancelling speakerphone |
| Cannot interrupt it | Lower `barge_in.min_speech_ms` and `barge_in.echo_margin_db`; speak closer to the mic |
| Volume dips but it keeps talking | That was a rejected candidate (`barge_in_rejected` shows why); usually echo, which is correct |

## Server

| Symptom | Fix |
|---------|-----|
| Transcription "down" | Look at the server log for the faster-whisper error. On Windows with `device = cuda`, install the CUDA 12 runtime or switch to `cpu` / `int8` |
| Voice "down" | Voices missing: rerun setup without `--skip-voices`; or Piper not on PATH |
| Embeddings "down" | `ollama pull nomic-embed-text`, then Re-index everything |
| `/admin` says "Admin UI not built" | Install Node 18+, then `cd server/admin-ui && npm install && npm run build` |
| openWakeWord import errors | `pip install --no-deps openwakeword==0.6.0` and `pip install tqdm requests scikit-learn`, then download models: `python -c "import openwakeword.utils as u; u.download_models()"` |
| Port 8000 in use | Change `[SERVER] port` and the devices' `[SERVER] port` |

## Training

| Symptom | Fix |
|---------|-----|
| Train button disabled | No synthetic voices and fewer than 10 accepted wake phrases; record more |
| Many samples "not taken: did not sound like the wake phrase" | Speak more clearly, or check that Whisper loads (Transcription ready); use "Use anyway" for good takes |
| "This computer's mic" unavailable | The page is not on `localhost` or `https`; record on the device or upload |
| Low catch rate after training | More real wake phrases from the people and distances that fail |
| Many false accepts after training | More other speech and room sound; especially sound-alikes |

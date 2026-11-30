# Settings Reference

Runtime settings are edited on the **Settings** page of the admin console and apply to the next frame or the next request; nothing restarts. They are saved to `server/data/settings.json`. An invalid value is rejected and nothing changes. You can also set them through the API with `updateSettings` (see [GraphQL API](GraphQL-API)).

## Wake word

| Setting | Key | Default | Range | What it does |
|---------|-----|---------|-------|--------------|
| Detection threshold | `wake.threshold` | 0.5 | 0.05 to 0.99 | Score a frame needs. Raise if the assistant wakes by itself; lower if it misses you. Training sets this from its test results |
| Extra threshold while speaking | `wake.speaking_boost` | 0.15 | 0 to 0.5 | Added while the assistant talks, so its own voice does not wake it |
| Frames needed | `wake.trigger_frames` | 2 | 1 to 8 | How many recent 80 ms frames must pass the threshold |
| Frame window | `wake.trigger_window` | 5 | 1 to 16 | How many recent frames are considered |
| Refractory seconds | `wake.refractory_s` | 1.5 | 0 to 5 | Ignore further hits for this long after one |
| VAD gate | `wake.vad_gate` | 0.3 | 0 to 0.95 | Frames with less speech probability than this cannot vote. Stops fans, doors and music from waking the assistant |
| Verify with speech recognition | `wake.verify` | on | | Whisper must also hear the wake phrase. Turn off only to diagnose |
| Verification score | `wake.verify_min_score` | 0.7 | 0.3 to 1 | How closely the transcript must match a wake phrase |

The active model is chosen on the Wake word page (`wake.active_model`).

## Microphone processing

| Setting | Key | Default | What it does |
|---------|-----|---------|--------------|
| Noise reduction | `audio.denoiser` | `spectral` | `spectral` is built in. `rnnoise` needs `pip install pyrnnoise`. `none` disables it |
| Noise reduction strength | `audio.denoise_strength` | 1.0 | 0 to 2. Higher removes more noise but can make speech sound thin |
| High-pass filter (Hz) | `audio.highpass_hz` | 80 | Removes rumble below this frequency. 0 turns it off |
| Wake word sees denoised audio | `audio.wake_uses_denoised` | off | Off feeds the wake model only high-passed audio, matching how it was trained |

Noise reduction applies to voice detection and speech recognition. Training samples are always stored unprocessed.

## Listening

| Setting | Key | Default | Range | What it does |
|---------|-----|---------|-------|--------------|
| Speech probability | `listen.speech_threshold` | 0.5 | 0.1 to 0.95 | Voice detector level that counts as speech |
| End of speech silence | `listen.end_silence_ms` | 700 | 300 to 2500 | Silence that ends a request. Lower is snappier; higher suits slow speakers |
| Silence after unfinished phrase | `listen.extended_silence_ms` | 1400 | 500 to 4000 | Used instead when the words so far end in "and", "the", "um" and similar |
| Give up if nothing said | `listen.no_speech_timeout_s` | 6 | 2 to 15 | After the wake word |
| Longest request | `listen.max_utterance_s` | 15 | 4 to 40 | Hard limit on one request |
| Follow-up window | `listen.follow_up_s` | 6 | 0 to 20 | After answering, speech within this time is taken as a new request without the wake word. 0 disables |
| Pre-roll | `listen.preroll_ms` | 400 | 100 to 1500 | Audio kept from before speech was detected, so the first syllable is not cut |

## Interruptions

| Setting | Key | Default | Range | What it does |
|---------|-----|---------|-------|--------------|
| Allow interrupting by voice | `barge_in.enabled` | on | | Off means only the wake word interrupts |
| Speech needed to interrupt | `barge_in.min_speech_ms` | 350 | 150 to 1500 | Sustained speech required; also used while the assistant is thinking |
| Speech probability while speaking | `barge_in.vad_threshold` | 0.7 | 0.3 to 0.98 | Stricter than normal because the assistant's voice is in the room |
| Louder than echo by | `barge_in.echo_margin_db` | 6 | 0 to 20 | How much louder than the assistant's measured echo a voice must be. Raise if the assistant interrupts itself |
| Duck volume to | `barge_in.duck_level` | 0.3 | 0 to 1 | Volume while the server checks a possible interruption |
| Merge window while thinking | `barge_in.merge_window_s` | 3 | 0 to 10 | Reserved for merging speech added while the assistant thinks |

## Answers

| Setting | Key | Default | Range | What it does |
|---------|-----|---------|-------|--------------|
| Max words per answer | `reply.max_words` | 45 | 10 to 200 | Added to the system prompt; overrides the profile's length rule |
| Creativity | `reply.temperature` | 0.3 | 0 to 1.2 | LLM temperature |
| Token limit | `reply.num_predict` | 120 | 32 to 512 | Hard cap on generated tokens |
| Extra tone instruction | `reply.tone` | blank | | e.g. "warm and upbeat" |
| Knowledge chunks per answer | `reply.top_k_chunks` | 3 | 1 to 8 | Passages retrieved per question (pinned notes are added on top) |

## Device

| Setting | Key | Default | Range | What it does |
|---------|-----|---------|-------|--------------|
| Speaker volume | `device.volume` | 0.8 | 0 to 1 | Sent to every connected device immediately |
| Forget conversation after | `device.session_reset_s` | 120 | 15 to 1800 | Quiet time after which a new wake starts a fresh conversation (a new visitor) |
| Play listening chirps | `device.earcons` | on | | Training beeps always play |

## Tuning recipes

| Problem | Try |
|---------|-----|
| Wakes when nobody said the phrase | Check the Live page for `wake_rejected` reasons. Record room sound and other speech, retrain. Raise `wake.threshold` by 0.05 |
| Misses the wake word | Record more takes from the people and distances that fail, retrain. Lower `wake.threshold` by 0.05 |
| Cuts people off mid-sentence | Raise `listen.end_silence_ms` to 900 or 1000 |
| Feels slow to answer | Lower `listen.end_silence_ms` to 500; use a GPU for Whisper |
| Interrupts itself | Raise `barge_in.echo_margin_db` to 9 to 12, lower the volume, or use an echo-cancelling speakerphone |
| Hard to interrupt | Lower `barge_in.min_speech_ms` to 250 and `barge_in.echo_margin_db` to 4 |
| Answers too long | Lower `reply.max_words` |

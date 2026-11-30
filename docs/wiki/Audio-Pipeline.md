# Audio Pipeline

Each connected device has its own pipeline on the server. Every 32 ms frame (512 samples at 16 kHz) from the Pi goes through it in order.

```mermaid
flowchart LR
    IN[Mic frame] --> RAW[(Raw ring buffer<br/>12 s)]
    IN --> HP[High-pass filter]
    HP --> DN[Denoiser]
    DN --> CLEAN[(Clean ring buffer<br/>12 s)]
    DN --> VAD[Silero VAD]
    IN --> LVL[Level meter]
    HP --> WAKE[Wake detector]
    VAD --> STATE{Session state}
    STATE --> WAKE
    STATE --> EP[Endpointer]
    STATE --> BI[Barge-in detector]
```

## Ring buffers

Two 12-second buffers, raw and clean, addressed by **absolute sample index**. Other components ask for "audio from sample N onward" without worrying about wrap-around. They provide:

- **Pre-roll:** when speech is detected, audio from up to `listen.preroll_ms` earlier is included, so the first syllable is never clipped.
- **Verification audio:** the 2 seconds before a wake hit.
- **Interruption audio:** speech that started while the assistant was talking.

## High-pass filter

A second-order Butterworth high-pass at `audio.highpass_hz` (80 Hz) removes DC offset, handling noise and building rumble. It keeps its state across frames, so there are no clicks at frame boundaries.

## Noise reduction

The built-in `spectral` denoiser is a streaming Wiener filter:

- 512-point STFT with 50% overlap and a square-root Hann window, which reconstructs the signal exactly when no noise is removed (16 ms delay).
- The noise estimate per frequency **falls fast and rises slowly**, so steady sounds (fans, air conditioning, hum) are learned within a second or two while speech, which is never steady for long, barely moves it.
- The gain uses the decision-directed a-priori SNR, which avoids the warbling "musical noise" of plain spectral subtraction, with a floor at -18 dB so speech never sounds hollow.

`rnnoise` (with `pip install pyrnnoise`) is available as an alternative, and `none` disables noise reduction. Denoised audio feeds the voice detector and speech recognition. The wake detector uses high-passed audio by default.

## Voice activity detection

Silero VAD (the ONNX model bundled with openWakeWord) gives a speech probability for every frame. Both the v4 and v5 model formats are supported. Each device has its own instance because the model carries state. If no model is found, an adaptive energy detector takes over.

## Levels

The level meter tracks the current level and a slow noise floor in dBFS (shown on the Live page), plus, while the assistant speaks, the **echo level**: how loud its own voice is at the microphone. The barge-in detector uses it.

## Endpointing

The endpointer decides when a request starts and ends:

| Event | Rule |
|-------|------|
| Speech start | 120 ms of frames above `listen.speech_threshold` |
| Pause | 280 ms of quiet: a speculative transcription starts |
| End | `listen.end_silence_ms` (700 ms) of quiet, or `listen.extended_silence_ms` (1400 ms) when the speculative transcript ends in an unfinished word such as "and", "the", "of", "um", "because" |
| No speech | Nothing for `listen.no_speech_timeout_s` (6 s) |
| Too long | `listen.max_utterance_s` (15 s) of request |

Quiet is hysteretic: a frame counts as quiet only below 60% of the speech threshold, so a breathy pause between words does not end the request.

Right after a wake word, the tail of "Hello Smart Assistant" itself is still in the air. The endpointer ignores sound until a 150 ms gap, or for up to 700 ms if the visitor runs straight into the question.

## Speculative transcription

The moment the trailing silence reaches 280 ms, Whisper starts on the audio so far in a worker thread. When the endpointer declares the end, the server checks whether any speech arrived after that snapshot. Usually none did, the transcript is already finished, and recognition appears to take no time at all. If the visitor kept talking, the speculation is discarded and a full transcription runs.

## Speech recognition

faster-whisper with greedy decoding, the language pinned (`[WHISPER] language`), and the profile's vocabulary prompt (organisation name, course names) to bias spelling. Common Whisper inventions on noise ("Thank you", "Thanks for watching") are dropped unless the audio is clearly speech. A small set of profile-specific fixes then runs ("may a devi" to "Maya Devi", "b tech" to "B Tech").

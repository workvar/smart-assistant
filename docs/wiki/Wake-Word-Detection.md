# Wake Word Detection

Wake word detection runs on the server, on the audio the Pi streams continuously. It has two stages: a fast neural detector on every frame and a speech-recognition check on every hit.

## Why on the server

- The Pi stays simple and cool.
- The server can afford the second stage, which removes most false wakes.
- Training samples can be recorded through the Pi's own microphone, because the server already has that stream.
- A newly trained model goes live instantly without copying anything to the Pi.

The trade-off: if the server or network is down, the device cannot wake. It shows solid red and reconnects on its own.

## Stage one: openWakeWord

```mermaid
flowchart LR
    F[32 ms frames] --> R[Regroup to 80 ms]
    R --> M[openWakeWord<br/>melspectrogram, embedding, classifier]
    M --> V{"Score over threshold<br/>and speech heard?"}
    V -->|vote| W[N of last M frames]
    W -->|enough votes| H[Hit]
```

Guards against false triggers:

| Guard | Setting | Effect |
|-------|---------|--------|
| VAD gate | `wake.vad_gate` | A frame can only vote if Silero heard speech around it, so fans, doors and chair scrapes never count |
| N-of-M voting | `wake.trigger_frames`, `wake.trigger_window` | A single spike on an unrelated word is ignored; a real phrase spans several frames |
| Refractory period | `wake.refractory_s` | One phrase cannot fire twice |
| Stricter while speaking | `wake.speaking_boost` | the assistant's own voice is less likely to wake it |

The wake model sees high-passed audio, not denoised audio, by default (`audio.wake_uses_denoised`), because that matches how it was trained.

## Stage two: verification

On a hit, the device moves to **Checking wake word** (soft blue) and starts recording the request straight away, so nothing the visitor says is lost. In parallel, Whisper transcribes the 2 seconds before the hit **without any prompt** (priming Whisper with the phrase would make it "hear" the phrase in noise). The transcript is compared with the wake phrases:

- Words are reduced to rough phonetic keys ("Assistant", "Assistent", "Asistant" all become the same), then compared word by word in order. The weakest word counts most, so "tell me" does not pass for "hi smart assistant".
- A window one word longer is also compared with spaces removed, catching splits such as "assist ant".
- The best score must reach `wake.verify_min_score` (0.7).

| Verdict | What happens |
|---------|--------------|
| Accepted | State becomes **Listening**, the device chirps, and the request already being captured continues |
| Rejected | The capture is dropped silently and the device returns to Waiting (or Ready for a follow-up). The Live page shows `wake_rejected` with what was heard |

Verification usually takes 150 to 400 ms on a CPU and less on a GPU, and visitors rarely notice because recording has already started.

## While the assistant is speaking

Saying the wake word mid-answer interrupts it. The same two stages run, with one more check: if the phrase appears in what the assistant itself has just said, the hit is treated as its own echo and ignored. See [Interruptions](Interruptions).

## Choosing a model

The registry offers, in order of preference when nothing is selected:

1. Trained models (`server/data/wake_models/`), newest first.
2. The profile's model (`wake.model_file` in the profile, looked for in `server/data/` and `client/`).
3. openWakeWord built-ins: `hey_jarvis`, `alexa`, `hey_mycroft`.

Pick one on the Wake word page; all connected devices reload it at once.

## Wake phrase text after the wake

Visitors often say everything in one breath: "Hello Smart Assistant what are the fees". The captured request may start with the end of the wake phrase, so the assistant strips a leading wake phrase (or its last word) from the transcript before answering. If someone says only "Hello Smart Assistant" and pauses, the endpointer ignores the tail of the phrase and waits for the actual question.

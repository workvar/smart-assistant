# Wake Word Training

A good wake model is the difference between a receptionist people trust and one they ignore. The assistant can train its own from your recordings in a few minutes, entirely on the server, from the **Wake word** page of the admin console.

## The three kinds of sample

| Kind | Suggested | What to record |
|------|-----------|----------------|
| The wake phrase | 40 or more | "Hello Smart Assistant" once per take. Several people; men and women; near and far; quiet and loud; tired and cheerful |
| Other speech | 20 or more | Ordinary sentences, the greeting on its own ("hello"), and sound-alikes ("hello smart assistance", "hi start assistant", "yellow smart assistant") |
| Room sound | 5 or more | 10 seconds of the room as it normally is: chatter, fans, traffic |

Real recordings from the actual room and microphone matter far more than anything synthetic. Thirty good takes from five people beat hundreds of generated ones.

## Recording

### On the device (recommended)

1. Choose the sample kind, select **Device mic**, press **Record**.
2. The device beeps and turns amber. Wait for the beep to finish, then speak.
3. Recording stops half a second after you stop speaking (room sound records for 10 seconds).
4. The device answers with a rising pair of notes and a **green** flash if the take was used, or a low double tone and a **red** flash if not. The page shows **Sample taken** or **Sample not taken** with the reason, what Whisper heard, and a playback control.

Tick **Keep going** and the next take starts automatically 1.2 seconds later, so one person can record twenty takes without touching the screen. Untick to stop.

The device must be Waiting or Ready for a follow-up to record; it will not record in the middle of a conversation.

### In the browser

Choose **This computer's mic**. Press Record, speak, press Stop (or wait: it stops after 3, 5 or 10 seconds depending on the kind). Browsers only allow this on `localhost` or `https`, so do it on the server machine itself.

### Upload

Choose **Upload files** and select WAV files (MP3, M4A and WebM work when ffmpeg is installed). To import a folder from the command line:

```bash
cd server
venv/bin/python -m app.tools.import_samples <folder of WAV files> --kind positive
```

## The quality check

Every take is measured as it arrives:

| Check | Rejects when |
|-------|--------------|
| Clipping | More than 0.5% of samples at full scale ("too loud") |
| Level | Peak below -35 dBFS ("too quiet") |
| Speech present | Less than 0.3 s above the noise floor ("no speech detected") |
| Length (wake phrase) | More than 3.5 s of speech ("say just the wake phrase") |
| Phrase (wake phrase) | Whisper's transcript matches the phrase below 0.55 |
| Phrase (other speech) | Whisper's transcript matches the phrase 0.8 or above ("record it as a positive instead") |
| Room sound | Shorter than 2 s |

Noisy takes (signal to noise under 8 dB) are kept with a warning. If the check is wrong, use **Use anyway** or **Exclude** on the sample.

## Training

Press **Train a new model**. The phrases box takes comma-separated variants ("Hello Smart Assistant, Hi Smart Assistant"). One run at a time; the device keeps using the current model meanwhile.

```mermaid
flowchart TD
    A[Accepted recordings] --> S[Split: 80% train, 20% held out]
    V[Kokoro voices saying the phrase,<br/>near misses and ordinary sentences] --> S
    S --> G[Augment: speed, room reverb,<br/>your room sound at random SNR, level]
    G --> F[openWakeWord embeddings<br/>16 x 96 per 1.28 s window]
    F --> T[Logistic regression,<br/>regularisation picked by cross-validation]
    T --> E[Test on held-out clips,<br/>choose threshold]
    E --> O[Export ONNX, register, activate]
```

| Stage | Detail |
|-------|--------|
| Synthetic positives | 120 clips cycling every English Kokoro voice at speeds 0.85 to 1.2 |
| Synthetic negatives | 240 clips of near misses derived from the phrase (word swaps from the profile's confusables, the greeting alone, the name alone) and ordinary sentences |
| Weighting | Real wake recordings count three times, real other speech twice |
| Augmentation | 5 variants per positive, 2 per negative: speed change, synthetic room reverb, your room sound mixed at 3 to 20 dB SNR, gain from -12 to +3 dB, random padding |
| Features | openWakeWord's speech embedding model, the same features used at run time |
| Classifier | Standardised logistic regression, balanced classes, C chosen from 0.05, 0.2 and 1.0 by F1 |
| Test | Held-out real recordings when you have at least five, otherwise synthetic. The threshold is set just above the highest score any held-out negative reached (kept between 0.3 and 0.9) |

The result reads like: *caught 94% of the held-out wake phrases and fired on 0 of 48 other clips at threshold 0.55.* The new model becomes active on every device at once, and its threshold is copied into Settings. Every model stays in the list, so you can switch back with **Use this model**.

Without Kokoro voices installed, training uses your recordings only and needs at least 10 accepted wake phrases.

## Getting to a reliable model

1. Record 30 or more wake phrases from at least four people at the desk.
2. Record 20 other-speech takes, especially sound-alikes.
3. Record 5 room-sound takes at a busy time.
4. Train. If the result catches less than 90%, record more wake phrases from the people or distances it misses.
5. Use it for a day. Watch the Live page: every ignored false wake shows `wake_rejected` with what Whisper heard. Record those situations as other speech and retrain.

## Files

Samples are stored in `server/data/wake_samples/<kind>/<id>.wav` (16 kHz mono) with metadata in `index.json`. Models are in `server/data/wake_models/<id>/` with a `meta.json` holding the phrases and test results.

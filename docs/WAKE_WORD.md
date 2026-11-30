# Training the wake word

Everything happens on the **Wake word** page of the admin UI.

## What to record

| Type | How many | What |
|------|----------|------|
| The wake phrase | 40 or more | "Hello Smart Assistant", once per take. Several people, near and far, normal and tired voices. |
| Other speech | 20 or more | Sentences people say at the desk, similar-sounding phrases ("hello smart assistance", "hi start assistant"), the greeting on its own. |
| Room sound | 5 or more | 10 seconds of the room as it normally is. |

Record **on the device mic** whenever you can: it is the microphone and room the
model will actually hear. Choose "Device mic", press Record, wait for the beep
(the LEDs turn amber), speak, and the device answers with a rising tone and a
green flash when the take is used, or a low double tone and a red flash when it
is not. The page shows the reason (too quiet, clipping, no speech, did not sound
like the phrase). Tick "Keep going" to record take after take hands free.

You can also record with this computer's microphone (only on the server machine
itself, because browsers block microphones on plain `http` from other machines)
or upload WAV/MP3 files. Old recordings can be imported with
`python -m app.tools.import_samples <folder> --kind positive`.

If the automatic check is wrong, use "Use anyway" or "Exclude" on a sample.

## Training

Press **Train a new model**. The trainer:

1. Renders the phrase in every installed Kokoro voice at several speeds (and
   near misses plus ordinary sentences as negatives).
2. Adds room reverb, background noise from your room recordings, speed and level
   changes.
3. Extracts openWakeWord audio embeddings and fits a classifier.
4. Tests it on recordings it never saw, reporting how many wake phrases it caught
   and how many other clips set it off, and picks a threshold.
5. Activates the new model on every connected device immediately.

It takes a few minutes. The device keeps working with the old model meanwhile.
Every model stays listed, so you can switch back with one click.

## Why false triggers stay rare

Detection happens in two stages on the server. openWakeWord scores each 80 ms
of audio, and a hit only counts when the voice detector heard speech and several
consecutive frames agree. Each hit is then transcribed by Whisper and must sound
like the wake phrase; while the assistant is talking, hits that match its own words are
ignored. Every rejection appears on the Live page with the reason, which is the
best guide to whether to retrain or adjust Settings.

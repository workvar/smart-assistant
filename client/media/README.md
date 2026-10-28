# Easter-egg media files

Drop two audio files in this directory before running Maya:

| Trigger phrase            | Filename                      | Suggested length |
|---------------------------|-------------------------------|------------------|
| "It's party time"         | `party.mp3` or `party.wav`    | 20–60 s          |
| "Sing happy birthday"     | `birthday.mp3` or `birthday.wav` | 20–40 s       |

Files are played from disk via `mpg123` (mp3) or `aplay` (wav) — no
runtime fetching, no network use. They go out the same audio device as
TTS, so they respect the `aplay_device` config.

If a file is missing, Maya still runs the LED show and logs a warning.

`.mp3` requires mpg123:

    sudo apt install mpg123

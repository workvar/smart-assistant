# Client Code Reference

A map of `client/smart_assistant_client/` for people who need to change or fix the desk device. The client has one job: move audio and show state. If you find yourself adding decision logic here, it probably belongs on the server (see [Architecture](https://github.com/workvar/mayaai-server/wiki/Architecture)).

## Threads and data flow

```mermaid
flowchart LR
    MIC[PyAudio input callback<br/>audio thread] -->|512-sample frames| Q[Link mic queue]
    Q --> SEND[Link._sender<br/>asyncio] -->|0x01 frames| WS[(WebSocket)]
    WS --> RECV[Link._receiver]
    RECV -->|JSON| DEV[Device.handle]
    RECV -->|0x02 audio| MIX[Mixer.feed]
    DEV --> MIX
    DEV --> LED[LedStrip<br/>own thread]
    MIX -->|render frames| OUT[PyAudio output callback<br/>audio thread]
    OUT -->|started / drained / stopped| REP[report] --> WS
```

- The **audio thread** (PyAudio callbacks) never touches the network. The mic callback hands frames to the event loop with `loop.call_soon_threadsafe`; the output callback pulls mixed audio from `Mixer.render`.
- The **asyncio loop** runs the `Link`: connect, send `hello`, then three tasks (sender, receiver, 30 s stats reporter). Any task failing ends the session and the loop reconnects.
- The **LED thread** animates the current pattern; `show()` and `flash()` only swap the pattern.

## Modules

| Module | Key items | Notes |
|--------|-----------|-------|
| `__main__.py` | `main()` | `--config`, `--server URL`, `--list-devices`, `--led-test` |
| `config.py` | `ClientConfig`, `load_config()` | All keys optional; `[SERVER] url` overrides host/port/tls; `num_pixels = auto` means 300 |
| `app.py` | `run(cfg)`, `cpu_temp()` | Builds `LedStrip`, `Mixer`, `Device`, `Link`, `AudioIO` and wires the callbacks |
| `link.py` | `Link` | `run_forever()` with backoff 0.5 s doubling to 10 s; `SILENCE_TIMEOUT_S = 15`; drops queued mic audio while disconnected; counts `dropped` frames |
| `protocol.py` | `pack_mic`, `unpack_audio`, `MIC_RATE`, `FRAME_SAMPLES` | Must stay byte-compatible with `server/app/device/protocol.py` |
| `device.py` | `Device.handle(msg, send)` | Maps `state`, `play_start`, `play_end`, `stop_audio`, `duck`, `unduck`, `volume`, `cue`, `led`, `ping`, `welcome`, `error`. No networking, so it is unit-tested with a fake `send` |
| `mixer.py` | `Mixer` | One speech stream at a time keyed by stream id, stale ids dropped, fades on stop, duck/unduck ramps, master volume, earcons mixed on top, reports `started`/`drained`/`stopped` |
| `audio_io.py` | `AudioIO`, `list_devices()` | Callback-mode input at 16 kHz in 512-sample (32 ms) buffers, output at 22050 Hz; `xruns` counter |
| `cues.py` | `build_cues(rate)` | Earcons generated in code: `wake`, `listen_end`, `error`, `stop_ack`, `record_start`, `sample_ok`, `sample_bad` |
| `leds.py` | `LedStrip`, `COLORS`, `STATE_PATTERNS`, `solid`, `pulse`, `chase` | NeoPixel over SPI; becomes a no-op when the library or SPI is missing |
| `led_test.py` | `run_led_test(cfg)` | Cycles every state pattern |

## Audio formats

| Direction | Format |
|-----------|--------|
| Mic to server | 16 kHz, signed 16-bit little-endian mono, 512 samples per frame |
| Server to speaker | Rate announced in `play_start` (22050 Hz today), signed 16-bit mono |

If the server announces a different rate than `Mixer.rate`, the client logs a warning (`server audio rate X != Y`). Keep `ClientConfig.output_rate` and the server's TTS rate equal.

## Known limitations

- `playback` reports always send `played_ms: 0`; the server does its own timing.
- The client trusts the server completely. Anyone who can reach `/ws/device` can stream audio as a device, and anyone who can run a server on the configured address can drive the speaker.
- The LED library needs SPI enabled (`client/scripts/setup_leds.sh`) and the user in the `spi` and `gpio` groups (the systemd unit adds them).

## Debugging on the device

```bash
journalctl -u smart-assistant-client -f            # service logs
sudo systemctl stop smart-assistant-client
./scripts/run.sh                                     # run in the foreground
sed -i 's/^level = .*/level = DEBUG/' config.ini     # verbose logs
./scripts/run.sh --list-devices                      # check device indices
arecord -l && aplay -l                               # ALSA view of the same hardware
```

Log names: `smart_assistant` (start-up), `smart_assistant.device` (state changes, commands), `smart_assistant.leds`.

## Writing a different device

Any program that speaks the [Device Protocol](Device-Protocol) works: an ESP32 with an I2S mic, a desktop app, or a browser page. Use this client as the reference implementation.

---
*This page is a copy of [Client Code Reference](https://github.com/workvar/mayaai-server/wiki/Client-Code-Reference) from the system wiki in mayaai-server, which is the source of truth.*

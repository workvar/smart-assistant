# Smart Assistant device client (mayaai-client)

The desk device. It is deliberately thin: it streams the microphone to the server, plays the audio the server sends, plays short local earcons and shows the assistant's state on an LED strip. No speech models, wake word or voice detection run here, so a Raspberry Pi 4 stays cool and responsive.

It also runs on macOS or desktop Linux with the built-in mic and speaker, which is the easiest way to develop against the server.

Full guide: [Device Installation: Raspberry Pi](https://github.com/workvar/mayaai-client/wiki/Device-Installation-Raspberry-Pi). Hardware: [Hardware Guide](https://github.com/workvar/mayaai-client/wiki/Hardware-Guide). Code: [Client Code Reference](https://github.com/workvar/mayaai-client/wiki/Client-Code-Reference).

## System requirements

| Item | Requirement |
|------|-------------|
| Board | Raspberry Pi 4 (2 GB is plenty). Any Linux or macOS machine for development |
| OS | Raspberry Pi OS Bookworm (64-bit recommended), Debian/Ubuntu, or macOS |
| Python | 3.9 or newer, with `venv` |
| System packages | `python3-venv python3-dev portaudio19-dev libportaudio2` (Linux), `portaudio` via Homebrew (macOS) |
| Audio | USB microphone or, better, a USB speakerphone with hardware echo cancellation; speaker on 3.5 mm or USB |
| LEDs (optional) | WS2812 / NeoPixel strip on SPI: Data In to GPIO 10 (pin 19), 5 V to pin 2 or 4, GND to pin 6 |
| Network | Reaches the server on TCP 8000; about 0.3 Mbit/s each way; wired or 5 GHz Wi-Fi |

This repository is all the device needs. The server is [workvar/mayaai-server](https://github.com/workvar/mayaai-server); the full system wiki is the [mayaai-server wiki](https://github.com/workvar/mayaai-server/wiki).

## Install

Raspberry Pi, one shot (packages, venv, SPI for LEDs, systemd service):

```bash
git clone https://github.com/workvar/mayaai-client.git ~/smart-assistant/client
cd ~/smart-assistant/client
./scripts/setup-pi.sh                 # flags: --yes, --skip-leds, --skip-autostart
nano config.ini                       # [SERVER] host = the server's LAN IP
sudo systemctl restart smart-assistant-client
journalctl -u smart-assistant-client -f
```

Any machine, without the service:

```bash
./scripts/install.sh                  # system audio libs, venv, requirements, config.ini
./scripts/run.sh
```

## Configure

`config.ini` (copied from `config.example.ini`). Every key is optional.

| Section | Key | Default | Meaning |
|---------|-----|---------|---------|
| `SERVER` | `host`, `port` | `localhost`, `8000` | Server address |
| | `tls` | `false` | `true` uses `wss://` (server behind an HTTPS proxy) |
| | `url` | built from the above | Full URL, overrides host/port/tls, e.g. `ws://192.168.1.20:8000/ws/device` |
| `DEVICE` | `id` | the hostname | Name shown in the admin console. Two devices must not share an id |
| `AUDIO` | `device_index` | `-1` (system default) | Input device index |
| | `output_device_index` | `-1` | Output device index |
| | `mic_gain` | `1.0` | Software gain; prefer setting the level in `alsamixer` |
| `LED` | `enabled` | `true` | Drive the strip (silently skipped off a Pi) |
| | `num_pixels` | `8` | Pixel count; `auto` drives 300 |
| | `brightness` | `0.3` | 0 to 1 |
| `LOGGING` | `level` | `INFO` | `DEBUG` for detail |

## Run

```bash
./scripts/run.sh                                     # uses config.ini
./scripts/run.sh --server ws://192.168.1.20:8000/ws/device
./scripts/run.sh --list-devices                      # print audio device indices
./scripts/run.sh --led-test                          # cycle every LED state
venv/bin/python -m smart_assistant_client --config config.ini   # what run.sh does
```

On macOS, grant your terminal microphone access the first time.

## What the device does

| Server says | Device does |
|-------------|-------------|
| `state` | Shows the LED pattern for `idle`, `waking`, `listening`, `thinking`, `speaking`, `follow_up`, `training`, `error` |
| `play_start` / `0x02` audio / `play_end` | Plays the stream; reports `started`, `drained` or `stopped` |
| `stop_audio`, `duck`, `unduck`, `volume` | Fades out, lowers or restores volume |
| `cue` | Plays a local earcon (`wake`, `listen_end`, `error`, `stop_ack`, `record_start`, `sample_ok`, `sample_bad`) |
| `led` | Temporary LED flash (training feedback) |
| `ping` | Replies `pong`; also sends `stats` (CPU temperature, xruns, volume) every 30 s |

If it hears nothing for 15 s or the socket closes, it shows solid red and reconnects with backoff from 0.5 s to 10 s. The full wire format is in [Device Protocol](https://github.com/workvar/mayaai-client/wiki/Device-Protocol).

## Code layout

| Module | Responsibility |
|--------|----------------|
| `__main__.py` | CLI: `--config`, `--server`, `--list-devices`, `--led-test` |
| `config.py` | `ClientConfig` from `config.ini` |
| `app.py` | Wires audio, mixer, device, LEDs and link together |
| `link.py` | Persistent WebSocket: hello, reconnect with backoff, silence watchdog, stats |
| `device.py` | Applies server JSON commands to mixer, LEDs and cues |
| `mixer.py` | Playback buffer per stream id, fades, ducking, volume, earcon mixing (hardware independent) |
| `audio_io.py` | PyAudio callback-mode mic input and speaker output, device listing |
| `cues.py` | Earcons synthesised in code |
| `leds.py`, `led_test.py` | WS2812 patterns on SPI with a no-op fallback |
| `protocol.py` | Binary frame packing shared with the server |

## Tests

```bash
venv/bin/python -m pytest tests
```

`test_mixer.py` covers playback, stale stream dropping, fades and ducking. `test_device.py` covers command handling, ping/pong, LED flashes, disconnects, framing and config parsing. No audio hardware is needed.

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| Solid red LED forever | Check `[SERVER] host`, that the server runs, and that its firewall allows TCP 8000 |
| `--list-devices` shows nothing / PortAudio errors | Install `portaudio19-dev libportaudio2`, rerun `./scripts/install.sh`; check `arecord -l` |
| Mic level does not move in the admin console | Wrong `device_index`; capture level in `alsamixer`; macOS mic permission |
| LEDs dark | Run `./scripts/setup_leds.sh`, reboot so SPI is on, check wiring and a shared ground for external 5 V |
| Choppy audio, "frames lost" | Use Ethernet or 5 GHz Wi-Fi |
| The assistant interrupts itself | Lower the speaker volume, separate mic and speaker, raise "Louder than echo by" in Settings |

Device wiki: [mayaai-client wiki](https://github.com/workvar/mayaai-client/wiki), published from `docs/wiki/` with `bash docs/publish-wiki.sh`. More: [INSTALL.md](INSTALL.md), [Troubleshooting](https://github.com/workvar/mayaai-server/wiki/Troubleshooting).

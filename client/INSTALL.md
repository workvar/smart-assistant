# Maya AI Pi Client — From-Scratch Install

Target hardware: Raspberry Pi 4 / 5 with Pi OS Bookworm 64-bit.
Assumes the Maya AI **server** is already running somewhere reachable on the network.

## 1. Flash and boot the Pi

1. Flash Raspberry Pi OS (64-bit, Bookworm) with the Raspberry Pi Imager.
2. In Imager → settings, pre-configure: hostname, user, Wi-Fi, SSH on. Saves you a monitor/keyboard.
3. Boot the Pi, SSH in.
4. Update once:
   ```bash
   sudo apt update && sudo apt full-upgrade -y && sudo reboot
   ```

## 2. Plug in audio hardware

- USB mic (or ReSpeaker / I2S HAT) — required.
- 3.5 mm or USB speaker — required.
- WS281x RGB ring on SPI MOSI (GPIO 10) — optional; skip with `--skip-leds` later.

After reboot, confirm the kernel sees the mic:
```bash
arecord -l
```

## 3. Clone the repo

```bash
cd ~
git clone <your-repo-url> maya-ai
cd maya-ai/raspberry-pi
```

## 4. One-shot setup

```bash
chmod +x scripts/setup-pi.sh
./scripts/setup-pi.sh --skip-autostart
```

`--skip-autostart` is important — you already manage `maya-client.service` by hand; the setup script won't touch systemd with this flag.

What it does, in order:
1. `install.sh` — apt deps (portaudio, espeak-ng, ffmpeg), creates `venv/`, installs Python packages, pulls openWakeWord + Whisper models.
2. `setup_leds.sh` — enables SPI, installs `mpg123` and NeoPixel libs. Skip with `--skip-leds` if no LEDs.
3. `prerender_voices.sh` — generates the fixed-phrase voice cache so first response isn't slow.

Run with `--yes` to accept all prompts non-interactively.

## 5. Configure

```bash
cp config.example.ini config.ini
nano config.ini
```

Set at minimum:
- `[SERVER] host` — IP of the Maya server box.
- `[SERVER] port` — usually 8000.
- `[AUDIO] input_device_index` — find it with `./scripts/run.sh --list-devices`.
- `[LEDS] enabled` — `false` if you skipped LED setup.
- `[WAKE_WORD] model` — comma-separated paths to the `.onnx` model(s) you'll train next.

## 6. Train the wake word (on the Pi)

The training script auto-detects the Pi and caps BLAS/ORT threads accordingly:

```bash
source venv/bin/activate
python train_wake_word.py --phrase "Hello Maya" --output hello_maya.onnx
```

Output lands in the project root. Update `config.ini`'s `[WAKE_WORD] model =` to point at it. Re-test any time:
```bash
python train_wake_word.py --output hello_maya.onnx --test-only
```

## 7. First run (manual)

```bash
./scripts/run.sh
```

Say the wake phrase; you should see it pick up the trigger and forward audio to the server. Ctrl-C to stop.

If something's off:
- `./scripts/run.sh --list-devices` — wrong mic index.
- `./scripts/run.sh --test-tts` — verify the speaker works.
- `tail -F` the server logs to see what the Pi is sending.

## 8. Enable auto-start

You already have `maya-client.service` configured on this Pi. Just make sure it points at the new install paths:

```bash
sudo systemctl status maya-client
sudo systemctl restart maya-client
journalctl -u maya-client -f
```

If you ever need to edit the unit, the template in `raspberry-pi/maya-client.service` shows the expected `WorkingDirectory` / `ExecStart` shape — point `WorkingDirectory` at the cloned `raspberry-pi/` folder and `ExecStart` at `<that-folder>/venv/bin/python client.py --config config.ini`.

## 9. Optional LED smoke test

```bash
./scripts/RGBtest.sh
```

## Common gotchas

- **PowerShell setup script throws "Unexpected token"**: that's Windows-only; on the Pi you'll only ever run `.sh` versions.
- **Piper voice not found**: re-run `./scripts/install.sh` — the voice download step is idempotent.
- **`tflite-runtime` install fails on Pi 5 / Python 3.12+**: harmless. The installer falls back to ONNX runtime, which is what the training script uses anyway.
- **No `/proc/device-tree/model`**: the platform check falls back to `/proc/cpuinfo`; if both are missing the script runs in "non-Pi" mode (no thread caps). Training still works, just unoptimized.

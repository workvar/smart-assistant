# Device Installation: Raspberry Pi

The device client is deliberately small. It captures the microphone in 32 ms frames, sends them to the server, plays whatever audio the server sends, and drives the LEDs. It runs no speech models, so a Raspberry Pi 4 stays cool and quick.

## Requirements

- Raspberry Pi 4 (2 GB or more) with Raspberry Pi OS Bookworm (64-bit recommended)
- Microphone and speaker; see the [Hardware Guide](Hardware-Guide)
- Network to the server, preferably wired Ethernet or 5 GHz Wi-Fi (about 0.3 Mbit/s each way)
- Optional WS2812 LED strip

## 1. Prepare the Pi

Flash Raspberry Pi OS with Raspberry Pi Imager. In the imager settings, set the hostname (for example `front-desk`; it becomes the device name in the admin console), enable SSH and set up Wi-Fi if needed. Then:

```bash
ssh pi@front-desk.local
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git
```

## 2. Install the client

Only the client repository is needed on the Pi.

```bash
git clone https://github.com/workvar/mayaai-client.git ~/smart-assistant/client
cd ~/smart-assistant/client
./scripts/setup-pi.sh
```

`setup-pi.sh` will:

1. Install `portaudio` and Python build tools, create `venv/` and install `requirements.txt` (PyAudio, websockets, numpy and the NeoPixel libraries).
2. Optionally enable SPI for the LED strip (`--skip-leds` to skip). A reboot may be needed the first time.
3. Optionally install and start the `smart-assistant-client` systemd service so the assistant starts at boot (`--skip-autostart` to skip).

Add `--yes` to accept everything without prompts.

## 3. Point it at the server

```bash
nano ~/smart-assistant/client/config.ini
```

```ini
[SERVER]
host = 192.168.1.20     ; the server's LAN address
port = 8000
```

Then `sudo systemctl restart smart-assistant-client`. All options are in [Configuration Files](https://github.com/workvar/mayaai-server/wiki/Configuration-Files#device-configini).

## 4. Check the audio

```bash
cd ~/smart-assistant/client
./scripts/run.sh --list-devices      # stop the service first: sudo systemctl stop smart-assistant-client
```

```
  0  in      USB PnP Sound Device: Audio (hw:1,0)  (44100 Hz)
  1  out     bcm2835 Headphones: - (hw:0,0)  (44100 Hz)
  ...
```

If the defaults pick the wrong devices, set `[AUDIO] device_index` and `output_device_index`. Set the microphone level with `alsamixer` (F4 for capture) so normal speech at a metre peaks around -12 dB on the Live page of the admin console.

## 5. Check the LEDs

```bash
./scripts/run.sh --led-test
```

It cycles through every state colour for 2.5 seconds each. Wiring is in the [Hardware Guide](Hardware-Guide#led-strip).

## Day to day

| Task | Command |
|------|---------|
| Logs | `journalctl -u smart-assistant-client -f` |
| Restart | `sudo systemctl restart smart-assistant-client` |
| Stop | `sudo systemctl stop smart-assistant-client` |
| Run by hand | `./scripts/run.sh` (stop the service first) |
| Update | `cd ~/smart-assistant/client && git pull && ./scripts/install.sh && sudo systemctl restart smart-assistant-client` |

## What the device does on its own

- Connects to `ws://<host>:<port>/ws/device` and sends a `hello` with its hostname.
- Reconnects with backoff from 0.5 s up to 10 s whenever the link drops, and shows solid red meanwhile.
- Treats the link as dead if nothing arrives for 15 s (the server pings every 5 s).
- Reports CPU temperature, audio underruns and dropped frames every 30 s.

Everything else is decided by the server. See [Device Protocol](Device-Protocol).

---
*This page is a copy of [Device Installation Raspberry Pi](https://github.com/workvar/mayaai-server/wiki/Device-Installation-Raspberry-Pi) from the system wiki in mayaai-server, which is the source of truth.*

# Installing the device client on a Raspberry Pi 4

The Pi is deliberately thin: it streams its microphone to the server, plays the
audio it receives and shows the state on an LED strip. No speech models run
here, so a Pi 4 stays cool and responsive.

## Hardware

- Raspberry Pi 4 (2 GB is plenty) running Raspberry Pi OS Bookworm.
- A USB microphone, or better, a USB speakerphone or mic array with built-in
  echo cancellation (for example a conference speakerphone). Hardware echo
  cancellation makes interrupting the assistant while it talks far more reliable.
- A speaker on the 3.5 mm jack or USB.
- Optional WS2812 LED strip: Data In to GPIO 10 (pin 19), 5 V to pin 2 or 4,
  GND to pin 6. More than about 5 LEDs needs its own 5 V supply with a shared ground.

## Install

```bash
git clone https://github.com/workvar/mayaai-client.git ~/smart-assistant/client
cd ~/smart-assistant/client
./scripts/setup-pi.sh            # installs, sets up SPI for LEDs, starts on boot
nano config.ini                  # [SERVER] host = the server's LAN IP
sudo systemctl restart smart-assistant-client
journalctl -u smart-assistant-client -f     # watch the logs
```

Only this repository (mayaai-client) is needed on the Pi.

## Check the audio

```bash
./scripts/run.sh --list-devices   # pick indices for [AUDIO] if the defaults are wrong
alsamixer                         # set the mic capture level so speech peaks around -12 dB
./scripts/run.sh --led-test       # cycles every LED state
```

Then open the admin UI on the server, go to **Live**, and talk: the level meter
should move. Room noise around -60 dB and speech around -30 to -15 dB is ideal.

## What the LEDs mean

| LED | State |
|-----|-------|
| Solid red | Not connected to the server (it retries on its own) |
| Off | Waiting for the wake word |
| Soft blue | Checking the wake word |
| Solid blue | Listening |
| Pulsing violet | Thinking |
| Moving cyan | Speaking |
| Slow blue breathing | Follow-up: speak without the wake word |
| Amber | Recording a training sample (green or red flash after) |

## Troubleshooting

- **Red LED forever:** check `[SERVER] host`, that the server is running, and
  that port 8000 is open in the server's firewall (Windows Defender Firewall
  asks on first run).
- **Choppy audio or "audio frames lost" in the UI:** use wired Ethernet or a
  5 GHz Wi-Fi network; the link needs about 0.3 Mbit/s each way.
- **The assistant interrupts itself:** lower the speaker volume, move the mic away from
  the speaker, or raise "Louder than echo by" under Settings, Interruptions.

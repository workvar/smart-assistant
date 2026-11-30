# Hardware Guide

## Bill of materials

| Part | Recommendation | Why |
|------|----------------|-----|
| Computer | Raspberry Pi 4, 2 GB or more | Plenty for streaming audio; no models run on it |
| Power | Official 5.1 V 3 A USB-C supply | Under-voltage causes audio glitches |
| Microphone and speaker | A USB conference speakerphone with echo cancellation | Best results for interrupting the assistant while it talks |
| Alternative mic | USB microphone or a ReSpeaker USB mic array | Fine for wake word and requests |
| Alternative speaker | Powered speaker on the 3.5 mm jack or USB | |
| Network | Ethernet, or 5 GHz Wi-Fi | Steady audio both ways |
| LEDs (optional) | WS2812 / NeoPixel strip or ring | State feedback visitors can see |
| Case | Ventilated case with the mic facing the visitor | |

## Microphone and speaker placement

Interruptions work by telling a visitor's voice apart from the assistant's own voice coming back through the microphone. The server measures that echo and rejects anything matching what the assistant just said, but physics helps a lot:

- A **speakerphone with hardware echo cancellation** removes most of the assistant's voice before it reaches the server. This is the single biggest improvement for barge-in.
- Otherwise, put the speaker **behind or beside** the microphone, not facing it, and keep at least 30 cm between them.
- Keep the speaker volume moderate. Volume is set from the admin console (Settings, Device, Speaker volume).
- Aim the microphone where visitors stand, roughly 0.5 to 1.5 m away.
- Avoid placing the device next to fans, air conditioning vents or a printer. The server's noise reduction removes steady hum, but less noise is always better.

## Levels

Open the Live page of the admin console and watch the meta line under the state:

| Reading | Good value |
|---------|------------|
| Room (noise floor) | Around -60 to -50 dB |
| Mic while someone talks at a metre | Around -30 to -15 dB |
| Above -3 dB | Clipping; lower the capture level in `alsamixer` |

## LED strip

WS2812 strips are driven over SPI so they do not interfere with the Pi's audio.

| Strip wire | Pi header pin |
|------------|---------------|
| Data In (DIN) | Pin 19 (GPIO 10, SPI MOSI) |
| 5 V | Pin 2 or 4 |
| GND | Pin 6 |

- Up to about 5 LEDs can be powered from the Pi. More need a separate 5 V supply with its ground joined to the Pi's ground.
- At brightness 0.3, each LED draws up to about 20 mA; a 60-LED strip can need 1.2 A at full white.
- Enable SPI with `./scripts/setup_leds.sh` (or `sudo raspi-config nonint do_spi 0`) and reboot.
- Set `[LED] num_pixels` to the LED count, or `auto` for a long strip (drives 300, which is harmless on shorter strips).

### LED meanings

| Colour | State |
|--------|-------|
| Solid red | Not connected to the server |
| Off | Waiting for the wake word |
| Soft blue | Checking the wake word |
| Solid blue | Listening |
| Pulsing violet | Thinking |
| Moving cyan | Speaking |
| Slow soft-blue pulse | Ready for a follow-up |
| Amber | Recording a training sample |
| Green flash / red flash | Training sample taken / not taken |

## Earcons

The Pi synthesises short tones locally so they play instantly:

| Sound | Meaning |
|-------|---------|
| Two rising notes | Wake word confirmed, listening |
| Two falling notes | Gave up listening (nothing was said) |
| Single short note | "Stop" understood |
| Low two-note tone | Error |
| Single beep | Training recording starts |
| Rising pair | Training sample taken |
| Low double tone | Training sample not taken |

Listening chirps can be turned off under Settings, Device.

---
*This page is a copy of [Hardware Guide](https://github.com/workvar/mayaai-server/wiki/Hardware-Guide) from the system wiki in mayaai-server, which is the source of truth.*

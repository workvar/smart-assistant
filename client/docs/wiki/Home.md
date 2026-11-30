# Smart Assistant device client

This wiki covers **mayaai-client**, the thin desk device for Smart Assistant: a Raspberry Pi 4 with a microphone, a speaker and an LED strip. It streams the microphone to the server, plays what the server sends and shows the assistant's state. All listening, thinking and talking happens on the server, [mayaai-server](https://github.com/workvar/mayaai-server).

| If you want to | Read |
|----------------|------|
| Install a device | [Device Installation: Raspberry Pi](Device-Installation-Raspberry-Pi) |
| Choose a microphone, speaker and LEDs | [Hardware Guide](Hardware-Guide) |
| Understand or reimplement the wire format | [Device Protocol](Device-Protocol) |
| Change or fix the client code | [Client Code Reference](Client-Code-Reference) |
| Install the server, train the wake word, add knowledge | [mayaai-server wiki](https://github.com/workvar/mayaai-server/wiki/Home) |
| Fix a problem | [Troubleshooting](https://github.com/workvar/mayaai-server/wiki/Troubleshooting) |

## Requirements at a glance

- Raspberry Pi 4 (2 GB or more) on Raspberry Pi OS Bookworm, Python 3.9+
- `python3-venv python3-dev portaudio19-dev libportaudio2`
- USB speakerphone with echo cancellation (best) or USB mic plus speaker
- Optional WS2812 strip on GPIO 10 (SPI)
- Network access to the server on TCP 8000

Full list: [System Requirements](https://github.com/workvar/mayaai-server/wiki/System-Requirements).

## Quick install

```bash
git clone https://github.com/workvar/mayaai-client.git ~/smart-assistant/client
cd ~/smart-assistant/client
./scripts/setup-pi.sh
nano config.ini                       # [SERVER] host = the server's LAN IP
sudo systemctl restart smart-assistant-client
```

## Tests

```bash
venv/bin/python -m pytest tests
```

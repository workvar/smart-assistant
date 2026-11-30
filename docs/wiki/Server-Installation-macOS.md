# Server Installation: macOS

The Mac is the recommended machine for testing and development. Apple Silicon runs Whisper `base.en` and Kokoro comfortably faster than real time on the CPU.

## Requirements

| Item | Version | Install |
|------|---------|---------|
| macOS | 12 or newer | |
| Homebrew | any | https://brew.sh |
| Python | 3.10 or newer (tested up to 3.14) | `brew install python@3.12` |
| Node.js | 18 or newer | `brew install node` |
| Ollama | current | https://ollama.com/download |
| ffmpeg (optional) | any | `brew install ffmpeg`, lets you upload MP3/M4A/WebM training samples |

## Install

```bash
cd smart-assistant/server
bash scripts/setup.sh
```

What it does, in order:

1. Creates `venv/` with the newest Python it finds and installs `requirements.txt`.
2. Installs `openwakeword==0.6.0` without its `tflite-runtime` dependency (no wheels exist for new Pythons; the assistant uses the ONNX backend) and downloads its models.
3. Downloads the Piper binary to `/opt/piper` and links it to `/usr/local/bin/piper` (asks for your password).
4. Downloads the voices into `voices/`: Kokoro (English), Piper Amy (English fallback) and Piper Priyamvada (Hindi).
5. Pulls the Ollama models named in `config.ini`.
6. Builds the admin console into `admin-ui/dist/`.
7. Copies `config.ini.example` to `config.ini` if you have none.

Skip steps with `--skip-venv`, `--skip-piper`, `--skip-voices` or `--skip-ollama`.

## Run

```bash
./scripts/run.sh                 # uses config.ini
./scripts/run.sh --config other.ini
```

Check it:

```bash
curl http://localhost:8000/health
# {"ok":true,"version":"2.0.0","asr":true,"tts":true,"devices":0}
```

`asr` and `tts` become `true` once the models finish loading in the background.

## Let the Pi reach the Mac

- Find the Mac's LAN address: `ipconfig getifaddr en0`.
- The first time the server runs, macOS may ask whether Python may accept incoming connections. Allow it, or add it under System Settings, Network, Firewall, Options.
- Keep the Mac awake while testing (`caffeinate -dims` in another terminal).

## Start on login (optional)

Create `~/Library/LaunchAgents/ai.smartassistant.server.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>ai.smartassistant.server</string>
  <key>WorkingDirectory</key><string>/Users/YOU/Projects/Smart Assistant/server</string>
  <key>ProgramArguments</key>
  <array>
    <string>/Users/YOU/Projects/Smart Assistant/server/venv/bin/python</string>
    <string>-m</string><string>app</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>/tmp/smart-assistant-server.log</string>
  <key>StandardErrorPath</key><string>/tmp/smart-assistant-server.log</string>
</dict>
</plist>
```

Then `launchctl load ~/Library/LaunchAgents/ai.smartassistant.server.plist`.

## Next

[Device Installation: Raspberry Pi](Device-Installation-Raspberry-Pi), [Configuration Files](Configuration-Files)

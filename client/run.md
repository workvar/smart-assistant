# Maya AI Raspberry Pi client

## How to run

Linux / macOS:
```bash
cd raspberry-pi
chmod +x scripts/install.sh && ./scripts/install.sh
# edit config.ini → set host to your server's IP
./scripts/run.sh
```

Windows (PowerShell):
```powershell
cd raspberry-pi
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\install.ps1
# edit config.ini → set host to your server's IP
.\scripts\run.ps1
```

## Layout
- `client.py`, `*.py` — client source
- `scripts/` — install, setup, run launchers (sh/bat/ps1)
- `wake_word_samples/{generic,hello_john,hello_maya}/` — training data
- `voices/`, `voice_cache/` — Piper voice models & pre-rendered cache
- `media/` — bundled audio cues
- `maya-client.service` — Linux systemd unit (managed by user)
- `maya-client.plist` — macOS launchd agent

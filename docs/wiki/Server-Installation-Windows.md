# Server Installation: Windows

The production server is a Windows PC. A machine with an NVIDIA GPU makes speech recognition several times faster and lets you use a larger, more accurate Whisper model.

## Requirements

| Item | Notes |
|------|-------|
| Windows 10 or 11, 64-bit | 16 GB RAM recommended |
| Python 3.10 or newer | From python.org. Tick "Add python.exe to PATH" |
| Node.js 18 or newer | From nodejs.org (LTS) |
| Ollama for Windows | From ollama.com. Runs as a background app |
| NVIDIA driver and CUDA 12 runtime (optional) | Only for GPU speech recognition |
| ffmpeg (optional) | `winget install Gyan.FFmpeg`, for MP3/M4A/WebM sample uploads |

## Install

Open PowerShell in the `server` folder:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
```

It does the same as the macOS script: virtual environment, packages, openWakeWord and its models, Piper, voices, Ollama models, the admin console, and `config.ini`. Skip steps with `-SkipVenv`, `-SkipPiper`, `-SkipVoices` or `-SkipOllama`.

Check the GPU (optional): `.\scripts\check_gpu.ps1`.

## Use the GPU for speech recognition

Edit `config.ini`:

```ini
[WHISPER]
model_size = small.en
device = cuda
compute_type = float16
```

`small.en` on a recent GPU is both faster and more accurate than `base.en` on a CPU. If the CUDA libraries are missing, faster-whisper fails to load; the admin console shows "Transcription: down" and the server log says why. Set `device = cpu` and `compute_type = int8` to fall back.

## Run

```powershell
.\scripts\run.ps1        # or scripts\run.bat
```

Open `http://localhost:8000/admin/` on the server, or `http://<server-ip>:8000/admin/` from any machine on the LAN.

## Open the firewall

The first run shows a Windows Defender Firewall prompt; allow Python on **Private** networks. To do it by hand (PowerShell as administrator):

```powershell
New-NetFirewallRule -DisplayName "Smart Assistant server" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

Make sure the network is set to Private (Settings, Network, Properties).

## Run as a service

See [Deployment and Operations](Deployment-and-Operations#windows-service) for running the server at boot with NSSM or Task Scheduler.

## Next

[Device Installation: Raspberry Pi](Device-Installation-Raspberry-Pi), [Configuration Files](Configuration-Files)

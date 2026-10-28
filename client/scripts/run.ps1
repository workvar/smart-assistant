# ============================================================
# Maya AI Receptionist -- Client Launcher (PowerShell)
# ============================================================
# Usage:
#   .\run.ps1                  # start Maya
#   .\run.ps1 --list-devices   # list mics
#   .\run.ps1 --test-tts       # test TTS
# ============================================================
$ErrorActionPreference = 'Stop'
$ProjectDir = Split-Path -Parent $PSScriptRoot
Set-Location -Path $ProjectDir

if (-not (Test-Path .\venv\Scripts\Activate.ps1)) {
    Write-Error "Virtual environment not found at $ProjectDir\venv. Run scripts\install.ps1 first."
    exit 1
}

. .\venv\Scripts\Activate.ps1
python client.py @args

# ============================================================
# Maya AI Receptionist - Client Installer (PowerShell)
# ============================================================
# Run from PowerShell:
#   Set-ExecutionPolicy -Scope Process Bypass; .\install.ps1
# ============================================================
$ErrorActionPreference = 'Stop'
Set-Location -Path (Join-Path $PSScriptRoot '..')

Write-Host "============================================"
Write-Host "  Maya AI Receptionist -- Windows Setup"
Write-Host "============================================"

# --- Python ---
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python not found on PATH. Install Python 3.10-3.13 and tick 'Add to PATH'."
    exit 1
}
python --version
$pyver = [int](python -c "import sys;print(sys.version_info.major*100+sys.version_info.minor)")

# --- [1/5] venv ---
Write-Host "`n[1/5] Creating Python virtual environment..."
if (Test-Path venv) { Remove-Item -Recurse -Force venv }
python -m venv venv
. .\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip wheel setuptools

# --- [2/5] PyAudio ---
Write-Host "`n[2/5] Installing PyAudio..."
try {
    pip install "PyAudio>=0.2.14"
} catch {
    Write-Warning "PyAudio wheel install failed. Trying pipwin fallback..."
    pip install pipwin | Out-Null
    pipwin install pyaudio
}

# --- [3/5] openwakeword ---
Write-Host "`n[3/5] Installing openwakeword..."
if ($pyver -ge 313) {
    Write-Host "Python >=3.13 -- using --no-deps (ONNX backend)"
    pip install openwakeword==0.6.0 --no-deps
} else {
    pip install openwakeword==0.6.0
}

# --- [4/5] requirements ---
Write-Host "`n[4/5] Installing remaining packages..."
pip install -r requirements.txt

# --- [5/5] Models + Piper voice ---
Write-Host "`n[5/5] Downloading models..."
python -c "import openwakeword.utils as u; u.download_models(); print('openWakeWord ready.')"
python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8'); print('Whisper base ready.')"

if (-not (Test-Path voices)) { New-Item -ItemType Directory voices | Out-Null }
$voiceBase = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium'
foreach ($f in 'en_US-amy-medium.onnx','en_US-amy-medium.onnx.json') {
    $dest = Join-Path 'voices' $f
    if (-not (Test-Path $dest)) {
        Invoke-WebRequest -Uri "$voiceBase/$f" -OutFile $dest -UseBasicParsing
    }
}

Write-Host "`n============================================"
Write-Host "  Installation complete!"
Write-Host ""
Write-Host "  1. Edit config.ini -- set SERVER host and port"
Write-Host "  2. List mics:  .\run.ps1 --list-devices"
Write-Host "  3. Start:      .\run.ps1"
Write-Host "============================================"

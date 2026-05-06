# ============================================================
# Maya AI Receptionist - Piper TTS Installer (Windows)
# ============================================================
# Installs the Piper binary, downloads the voice model used by
# the Pi clients, and runs a quick smoke test.
#
# Run from PowerShell, in this directory:
#   Set-ExecutionPolicy -Scope Process Bypass
#   .\install_piper.ps1
# ============================================================
$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

$VoiceName  = 'en_US-amy-medium'
$VoicesDir  = Join-Path $PSScriptRoot 'voices'
$HfBase     = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium'
$PiperRoot  = 'C:\piper'
$PiperZip   = Join-Path $env:TEMP 'piper_windows_amd64.zip'
$PiperRel   = 'https://github.com/rhasspy/piper/releases/latest/download/piper_windows_amd64.zip'

Write-Host "============================================"
Write-Host "  Piper TTS Setup (Windows)"
Write-Host "============================================"

# --- [1/4] Install Piper binary ---------------------------------
Write-Host "`n[1/4] Installing Piper binary..."

$existing = Get-Command piper -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "  Piper already on PATH: $($existing.Source)"
} else {
    Write-Host "  -> downloading $PiperRel"
    Invoke-WebRequest -Uri $PiperRel -OutFile $PiperZip -UseBasicParsing

    if (Test-Path $PiperRoot) {
        Write-Host "  Removing existing $PiperRoot"
        Remove-Item -Recurse -Force $PiperRoot
    }
    Write-Host "  -> extracting to $PiperRoot"
    Expand-Archive -Path $PiperZip -DestinationPath $PiperRoot -Force
    Remove-Item $PiperZip -Force

    # Some releases ship as C:\piper\piper\piper.exe — flatten if so.
    $nested = Join-Path $PiperRoot 'piper'
    if ((Test-Path (Join-Path $nested 'piper.exe')) -and -not (Test-Path (Join-Path $PiperRoot 'piper.exe'))) {
        Get-ChildItem $nested -Force | Move-Item -Destination $PiperRoot -Force
        Remove-Item $nested -Recurse -Force
    }

    if (-not (Test-Path (Join-Path $PiperRoot 'piper.exe'))) {
        throw "piper.exe not found under $PiperRoot — extraction layout unexpected."
    }
}

# --- [2/4] Add Piper to user PATH (persistent) ------------------
Write-Host "`n[2/4] Adding $PiperRoot to user PATH..."
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ([string]::IsNullOrEmpty($userPath)) { $userPath = '' }
if ($userPath -notlike "*$PiperRoot*") {
    $newPath = if ($userPath) { "$userPath;$PiperRoot" } else { $PiperRoot }
    [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
    Write-Host "  Added (effective in NEW terminals)."
} else {
    Write-Host "  Already on user PATH."
}
# Make this session pick it up too:
if ($env:Path -notlike "*$PiperRoot*") { $env:Path = "$env:Path;$PiperRoot" }

if (-not (Get-Command piper -ErrorAction SilentlyContinue)) {
    throw "'piper' not on PATH even after update — open a new PowerShell and re-run."
}
Write-Host "  OK: $((Get-Command piper).Source)"

# --- [3/4] Download voice model ---------------------------------
Write-Host "`n[3/4] Downloading voice model ($VoiceName)..."
New-Item -ItemType Directory -Force -Path $VoicesDir | Out-Null

function Get-IfMissing([string]$Url, [string]$Dest) {
    if ((Test-Path $Dest) -and ((Get-Item $Dest).Length -gt 0)) {
        Write-Host "  $(Split-Path $Dest -Leaf) already present — skipping."
    } else {
        Write-Host "  -> $(Split-Path $Dest -Leaf)"
        Invoke-WebRequest -Uri $Url -OutFile $Dest -UseBasicParsing
    }
}

Get-IfMissing "$HfBase/$VoiceName.onnx"      (Join-Path $VoicesDir "$VoiceName.onnx")
Get-IfMissing "$HfBase/$VoiceName.onnx.json" (Join-Path $VoicesDir "$VoiceName.onnx.json")

# --- [4/4] Smoke test -------------------------------------------
Write-Host "`n[4/4] Verifying with a synth test..."
$testWav = Join-Path $env:TEMP 'maya_piper_test.wav'
"Hello from the Maya server" |
    & piper --model (Join-Path $VoicesDir "$VoiceName.onnx") --output_file $testWav | Out-Null

if ((Test-Path $testWav) -and ((Get-Item $testWav).Length -gt 0)) {
    $bytes = (Get-Item $testWav).Length
    Write-Host "  OK: produced $bytes-byte WAV at $testWav"
} else {
    throw "Piper did not produce a WAV — check the voice file is valid."
}

Write-Host @"

============================================
  Piper TTS ready.
============================================
  Voice path (matches config.ini.example):
    voices\$VoiceName.onnx

  Next time you start server.py, the log will show:
    'Piper TTS ready (voice=$VoiceName.onnx).'

  Test playback:
    Start-Process $testWav
============================================
"@

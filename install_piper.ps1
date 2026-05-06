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

# Helper: locate piper.exe under a folder, regardless of zip layout.
function Find-PiperExe([string]$Root) {
    if (-not (Test-Path $Root)) { return $null }
    Get-ChildItem -Path $Root -Filter 'piper.exe' -Recurse -File -ErrorAction SilentlyContinue |
        Select-Object -First 1
}

# --- [1/4] Install Piper binary -------------------------------------------
Write-Host "`n[1/4] Installing Piper binary..."

$piperExe = $null
$existing = Get-Command piper -ErrorAction SilentlyContinue
if ($existing) {
    $piperExe = Get-Item $existing.Source
    Write-Host "  Piper already on PATH: $($piperExe.FullName)"
} else {
    if (Test-Path $PiperRoot) {
        Write-Host "  Removing existing $PiperRoot for a clean install"
        Remove-Item -Recurse -Force $PiperRoot
    }
    New-Item -ItemType Directory -Path $PiperRoot | Out-Null

    Write-Host "  -> downloading $PiperRel"
    Invoke-WebRequest -Uri $PiperRel -OutFile $PiperZip -UseBasicParsing

    Write-Host "  -> extracting to $PiperRoot"
    Expand-Archive -Path $PiperZip -DestinationPath $PiperRoot -Force
    Remove-Item $PiperZip -Force -ErrorAction SilentlyContinue

    $piperExe = Find-PiperExe $PiperRoot
    if (-not $piperExe) {
        Write-Host ""
        Write-Host "Contents of ${PiperRoot} (first 30 entries):" -ForegroundColor Yellow
        Get-ChildItem -Recurse $PiperRoot -ErrorAction SilentlyContinue |
            Select-Object -First 30 -ExpandProperty FullName |
            ForEach-Object { Write-Host "  $_" }
        throw "piper.exe not found anywhere under $PiperRoot. Extraction layout unrecognised; inspect $PiperRoot in Explorer and rerun."
    }
}

# --- [2/4] Add the directory containing piper.exe to user PATH ------------
$PiperBin = $piperExe.Directory.FullName
Write-Host "`n[2/4] Adding $PiperBin to user PATH..."

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ([string]::IsNullOrEmpty($userPath)) { $userPath = '' }
if ($userPath.Split(';') -notcontains $PiperBin) {
    if ($userPath) {
        $newPath = "$userPath;$PiperBin"
    } else {
        $newPath = $PiperBin
    }
    [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
    Write-Host "  Added (effective in NEW terminals)."
} else {
    Write-Host "  Already on user PATH."
}
# Make this PowerShell session pick it up so the smoke test below works.
if ($env:Path.Split(';') -notcontains $PiperBin) {
    $env:Path = "$env:Path;$PiperBin"
}

if (-not (Get-Command piper -ErrorAction SilentlyContinue)) {
    throw "'piper' still not on PATH. Open a fresh PowerShell window and re-run."
}
Write-Host "  OK: $((Get-Command piper).Source)"

# --- [3/4] Download voice model -------------------------------------------
Write-Host "`n[3/4] Downloading voice model ($VoiceName)..."
New-Item -ItemType Directory -Force -Path $VoicesDir | Out-Null

function Get-IfMissing([string]$Url, [string]$Dest) {
    if ((Test-Path $Dest) -and ((Get-Item $Dest).Length -gt 0)) {
        Write-Host "  $(Split-Path $Dest -Leaf) already present, skipping."
    } else {
        Write-Host "  -> $(Split-Path $Dest -Leaf)"
        Invoke-WebRequest -Uri $Url -OutFile $Dest -UseBasicParsing
    }
}

Get-IfMissing "$HfBase/$VoiceName.onnx"      (Join-Path $VoicesDir "$VoiceName.onnx")
Get-IfMissing "$HfBase/$VoiceName.onnx.json" (Join-Path $VoicesDir "$VoiceName.onnx.json")

# --- [4/4] Smoke test -----------------------------------------------------
Write-Host "`n[4/4] Verifying with a synth test..."
$testWav = Join-Path $env:TEMP 'maya_piper_test.wav'
"Hello from the Maya server" |
    & piper --model (Join-Path $VoicesDir "$VoiceName.onnx") --output_file $testWav | Out-Null

if ((Test-Path $testWav) -and ((Get-Item $testWav).Length -gt 0)) {
    $bytes = (Get-Item $testWav).Length
    Write-Host "  OK: produced $bytes-byte WAV at $testWav"
} else {
    throw "Piper did not produce a WAV. Check that the voice file is valid."
}

Write-Host ""
Write-Host "============================================"
Write-Host "  Piper TTS ready."
Write-Host "============================================"
Write-Host "  Binary directory on PATH: $PiperBin"
Write-Host "  Voice path (matches config.ini.example):"
Write-Host "    voices\$VoiceName.onnx"
Write-Host ""
Write-Host "  Next time you start server.py, the log will show:"
Write-Host "    'Piper TTS ready (voice=$VoiceName.onnx).'"
Write-Host ""
Write-Host "  Test playback:"
Write-Host "    Start-Process $testWav"
Write-Host "============================================"

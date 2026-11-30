# ============================================================
# Smart Assistant - one-shot server setup (Windows)
# ============================================================
# Run from PowerShell:
#   Set-ExecutionPolicy -Scope Process Bypass
#   .\scripts\setup.ps1
#
# Flags (all optional):
#   -SkipVenv      skip Python venv + pip install
#   -SkipPiper     skip Piper TTS binary install
#   -SkipVoices    skip voice model downloads (~400 MB)
#   -SkipOllama    skip Ollama model pull + health check
# ============================================================
param(
    [switch]$SkipVenv,
    [switch]$SkipPiper,
    [switch]$SkipVoices,
    [switch]$SkipOllama
)

$ErrorActionPreference = 'Stop'
$ScriptDir = $PSScriptRoot
$RepoRoot  = (Resolve-Path (Join-Path $ScriptDir '..')).Path
Set-Location -Path $RepoRoot

function Section([string]$msg) {
    Write-Host ""
    Write-Host "=== $msg ===" -ForegroundColor Cyan
}

Write-Host "============================================"
Write-Host "  Smart Assistant - Server Setup"
Write-Host "  $(Get-Date)  |  Windows"
Write-Host "============================================"

# ------------------------------------------------------------
# [1/4] Python venv + dependencies
# ------------------------------------------------------------
if (-not $SkipVenv) {
    Section "[1/4] Python virtual environment"

    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        Write-Error "Python not found on PATH. Install Python 3.10+ from https://www.python.org/downloads/ and tick 'Add to PATH'."
        exit 1
    }
    python --version

    if (Test-Path venv) {
        Write-Host "Removing existing venv\"
        Remove-Item -Recurse -Force venv
    }
    python -m venv venv
    . .\venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip wheel setuptools
    pip install -r requirements.txt
    pip install --no-deps "openwakeword==0.6.0"
    python -c "import openwakeword.utils as u; u.download_models()"
} else {
    Section "[1/4] Python venv - SKIPPED"
}

# ------------------------------------------------------------
# [2/4] Piper TTS binary (used for Hindi at runtime)
# ------------------------------------------------------------
if (-not $SkipPiper) {
    Section "[2/4] Piper TTS binary"

    $PiperRoot = 'C:\piper'
    $PiperZip  = Join-Path $env:TEMP 'piper_windows_amd64.zip'
    $PiperRel  = 'https://github.com/rhasspy/piper/releases/latest/download/piper_windows_amd64.zip'

    function Find-PiperExe([string]$Root) {
        if (-not (Test-Path $Root)) { return $null }
        Get-ChildItem -Path $Root -Filter 'piper.exe' -Recurse -File -ErrorAction SilentlyContinue |
            Select-Object -First 1
    }

    $existing = Get-Command piper -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Host "Piper already on PATH: $($existing.Source)"
        $piperExe = Get-Item $existing.Source
    } else {
        if (Test-Path $PiperRoot) { Remove-Item -Recurse -Force $PiperRoot }
        New-Item -ItemType Directory -Path $PiperRoot | Out-Null

        Write-Host "Downloading $PiperRel"
        Invoke-WebRequest -Uri $PiperRel -OutFile $PiperZip -UseBasicParsing

        Write-Host "Extracting to $PiperRoot"
        Expand-Archive -Path $PiperZip -DestinationPath $PiperRoot -Force
        Remove-Item $PiperZip -Force -ErrorAction SilentlyContinue

        $piperExe = Find-PiperExe $PiperRoot
        if (-not $piperExe) {
            throw "piper.exe not found anywhere under $PiperRoot - inspect $PiperRoot manually."
        }

        $PiperBin = $piperExe.Directory.FullName
        $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
        if ([string]::IsNullOrEmpty($userPath)) { $userPath = '' }
        if ($userPath.Split(';') -notcontains $PiperBin) {
            $newPath = if ($userPath) { "$userPath;$PiperBin" } else { $PiperBin }
            [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
            Write-Host "Added $PiperBin to user PATH (effective in NEW terminals)."
        }
        if ($env:Path.Split(';') -notcontains $PiperBin) {
            $env:Path = "$env:Path;$PiperBin"
        }

        if (-not (Get-Command piper -ErrorAction SilentlyContinue)) {
            throw "'piper' still not on PATH. Open a fresh PowerShell window and re-run."
        }
        Write-Host "Piper OK: $((Get-Command piper).Source)"
    }
} else {
    Section "[2/4] Piper binary - SKIPPED"
}

# ------------------------------------------------------------
# [3/4] Voice models (Kokoro for English, Piper for Hindi + Amy fallback)
# ------------------------------------------------------------
if (-not $SkipVoices) {
    Section "[3/4] Voice model downloads"

    $VoicesDir = Join-Path $RepoRoot 'voices'
    New-Item -ItemType Directory -Force -Path $VoicesDir | Out-Null

    function Get-IfMissing([string]$Url, [string]$Dest) {
        if ((Test-Path $Dest) -and ((Get-Item $Dest).Length -gt 0)) {
            Write-Host "  [skip] $(Split-Path $Dest -Leaf) already present"
        } else {
            Write-Host "  [get ] $(Split-Path $Dest -Leaf)"
            Invoke-WebRequest -Uri $Url -OutFile $Dest -UseBasicParsing
        }
    }

    $HfAmy  = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium'
    $HfHi   = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium'
    $Kokoro = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0'

    Get-IfMissing "$HfAmy/en_US-amy-medium.onnx"            (Join-Path $VoicesDir 'en_US-amy-medium.onnx')
    Get-IfMissing "$HfAmy/en_US-amy-medium.onnx.json"       (Join-Path $VoicesDir 'en_US-amy-medium.onnx.json')
    Get-IfMissing "$HfHi/hi_IN-priyamvada-medium.onnx"      (Join-Path $VoicesDir 'hi_IN-priyamvada-medium.onnx')
    Get-IfMissing "$HfHi/hi_IN-priyamvada-medium.onnx.json" (Join-Path $VoicesDir 'hi_IN-priyamvada-medium.onnx.json')
    Get-IfMissing "$Kokoro/kokoro-v1.0.onnx"                (Join-Path $VoicesDir 'kokoro-v1.0.onnx')
    Get-IfMissing "$Kokoro/voices-v1.0.bin"                 (Join-Path $VoicesDir 'voices-v1.0.bin')
} else {
    Section "[3/4] Voice models - SKIPPED"
}

# ------------------------------------------------------------
# [4/4] Ollama model pull + health check
# ------------------------------------------------------------
if (-not $SkipOllama) {
    Section "[4/4] Ollama"

    $DefaultModel = 'gemma3:4b'
    $Model = $DefaultModel
    if (Test-Path config.ini) {
        try {
            $Model = (python -c "import configparser,sys;c=configparser.ConfigParser();c.read('config.ini');print(c.get('OLLAMA','model',fallback='$DefaultModel').strip())").Trim()
            if (-not $Model) { $Model = $DefaultModel }
        } catch {
            $Model = $DefaultModel
        }
    }

    # Read the RAG embed model from config.ini too, falls back to
    # `nomic-embed-text` which the context_index.py default expects.
    $EmbedModel = 'nomic-embed-text'
    if (Test-Path config.ini) {
        try {
            $EmbedModel = (python -c "import configparser;c=configparser.ConfigParser();c.read('config.ini');print(c.get('RAG','embed_model',fallback='nomic-embed-text').strip())").Trim()
            if (-not $EmbedModel) { $EmbedModel = 'nomic-embed-text' }
        } catch {
            $EmbedModel = 'nomic-embed-text'
        }
    }

    if (Get-Command ollama -ErrorAction SilentlyContinue) {
        Write-Host "Pulling Ollama chat model: $Model"
        ollama pull $Model
        # Embedding model for the RAG vector index over the college context.
        # Small (~274 MB) and only used to score chunk relevance per query.
        Write-Host "Pulling Ollama embed model: $EmbedModel"
        ollama pull $EmbedModel
    } else {
        Write-Warning "ollama CLI not installed - skipping model pulls."
        Write-Host  "  Install from https://ollama.com then run:"
        Write-Host  "    ollama pull $Model"
        Write-Host  "    ollama pull $EmbedModel"
    }

    try {
        $resp = Invoke-RestMethod -Uri 'http://localhost:11434/api/tags' -TimeoutSec 3
        Write-Host "Ollama OK on :11434. Available models:"
        $resp.models | ForEach-Object { Write-Host "  - $($_.name)" }
    } catch {
        Write-Warning "Ollama not reachable on :11434 - start it before launching the server."
    }
} else {
    Section "[4/4] Ollama - SKIPPED"
}

Write-Host ""
Write-Host "============================================"
Write-Host "  Setup complete."
Write-Host ""
Write-Host "  Next steps:"
Write-Host "    1. Edit config.ini       (Ollama host/port/model, voice paths)"
Write-Host "    2. Add knowledge and train the wake word at http://localhost:8000/admin/"
Write-Host "    3. Start the server:"
Write-Host "         .\scripts\run.ps1"
Write-Host ""
Write-Host "  Health check: http://localhost:8000/health"
Write-Host "============================================"

Write-Host "`n=== Admin UI ==="
if (Get-Command npm -ErrorAction SilentlyContinue) {
    Push-Location admin-ui
    npm install --no-audit --no-fund
    npm run build
    Pop-Location
} else {
    Write-Warning "Node.js/npm not found. Install Node 18+ then run: cd admin-ui; npm install; npm run build"
}
if (-not (Test-Path config.ini)) { Copy-Item config.ini.example config.ini }
Write-Host "Done. Start with scripts\run.ps1, then open http://localhost:8000/admin/"


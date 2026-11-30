<#
.SYNOPSIS
    Reports whether this machine can move Ollama and Whisper onto a GPU.

.DESCRIPTION
    On CPU, gemma3:4b's prefill and Whisper's decode are the two largest
    fixed costs in every assistant turn. Moving both onto a CUDA GPU typically
    cuts total response time by more than every software optimisation in
    this repo combined, so it is worth confirming first.

    Read-only: this script inspects and reports, it changes nothing.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\check_gpu.ps1
#>

$ErrorActionPreference = 'Continue'

function Write-Section($text) {
    Write-Host ""
    Write-Host ("=" * 60) -ForegroundColor DarkGray
    Write-Host $text -ForegroundColor Cyan
    Write-Host ("=" * 60) -ForegroundColor DarkGray
}

function Write-Ok($t)   { Write-Host "  [ OK ]   $t" -ForegroundColor Green }
function Write-No($t)   { Write-Host "  [ NO ]   $t" -ForegroundColor Yellow }
function Write-Info($t) { Write-Host "  [ .. ]   $t" -ForegroundColor Gray }

$hasNvidia = $false
$vramMB = 0

# --------------------------------------------------------------------- #
Write-Section "1. Graphics hardware"

try {
    $gpus = Get-CimInstance Win32_VideoController -ErrorAction Stop
    foreach ($g in $gpus) {
        Write-Info "$($g.Name)  (driver $($g.DriverVersion))"
        if ($g.Name -match 'NVIDIA') { $hasNvidia = $true }
    }
    if (-not $gpus) { Write-No "No video controllers reported." }
} catch {
    Write-No "Could not query video controllers: $_"
}

# --------------------------------------------------------------------- #
Write-Section "2. NVIDIA driver / CUDA runtime"

$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
    Write-Ok "nvidia-smi found."
    try {
        $q = & nvidia-smi --query-gpu=name,memory.total,driver_version `
                          --format=csv,noheader,nounits 2>$null
        foreach ($line in $q) {
            $parts = $line -split ',\s*'
            $vramMB = [int]$parts[1]
            Write-Ok "GPU: $($parts[0])  |  VRAM: $($parts[1]) MB  |  driver: $($parts[2])"
        }
        $cuda = (& nvidia-smi 2>$null | Select-String 'CUDA Version').ToString()
        if ($cuda) { Write-Info $cuda.Trim() }
        $hasNvidia = $true
    } catch {
        Write-No "nvidia-smi present but returned an error: $_"
    }
} else {
    Write-No "nvidia-smi not on PATH, no NVIDIA driver, or drivers not installed."
    if ($hasNvidia) {
        Write-Info "An NVIDIA card was detected above, so installing the driver"
        Write-Info "would likely be enough: https://www.nvidia.com/download/index.aspx"
    }
}

# --------------------------------------------------------------------- #
Write-Section "3. Is Ollama already using the GPU?"

$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if ($ollama) {
    Write-Ok "ollama found."
    Write-Info "Loaded models (PROCESSOR column shows CPU vs GPU):"
    try {
        & ollama ps 2>$null | ForEach-Object { Write-Host "           $_" }
        Write-Info "If PROCESSOR reads '100% CPU', the model is not on the GPU."
        Write-Info "An empty list just means no model is currently resident , "
        Write-Info "ask the assistant something, then re-run this script."
    } catch {
        Write-No "Could not run 'ollama ps': $_"
    }
} else {
    Write-No "ollama not on PATH."
}

# --------------------------------------------------------------------- #
Write-Section "4. Can faster-whisper use CUDA?"

$venvPy = Join-Path $PSScriptRoot "..\venv\Scripts\python.exe"
$py = if (Test-Path $venvPy) { $venvPy } else { "python" }
Write-Info "Using interpreter: $py"

$probe = @'
import sys
try:
    import ctranslate2
    devs = ctranslate2.get_cuda_device_count()
    print(f"RESULT cuda_devices={devs}")
except Exception as e:
    print(f"RESULT error={e}")
'@

try {
    $out = $probe | & $py - 2>&1
    $line = ($out | Select-String 'RESULT').ToString()
    if ($line -match 'cuda_devices=(\d+)') {
        $n = [int]$Matches[1]
        if ($n -gt 0) {
            Write-Ok "ctranslate2 sees $n CUDA device(s), Whisper can run on GPU."
        } else {
            Write-No "ctranslate2 sees 0 CUDA devices."
            Write-Info "Usually means the CPU-only build is installed, or cuDNN is missing."
        }
    } else {
        Write-No "Probe failed: $line"
    }
} catch {
    Write-No "Could not run the Python probe: $_"
}

# --------------------------------------------------------------------- #
Write-Section "Recommendation"

if ($hasNvidia -and $smi) {
    Write-Host ""
    Write-Host "  A usable NVIDIA GPU is present. Two changes, in order of payoff:" -ForegroundColor White
    Write-Host ""
    Write-Host "  1. Ollama picks up the GPU automatically once the driver is" -ForegroundColor White
    Write-Host "     installed. Confirm with 'ollama ps' (section 3 above)." -ForegroundColor White
    if ($vramMB -gt 0 -and $vramMB -lt 6000) {
        Write-Host "     Note: $vramMB MB VRAM is tight for gemma3:4b. If it spills" -ForegroundColor Yellow
        Write-Host "     back to CPU, try a smaller model such as llama3.2:3b." -ForegroundColor Yellow
    }
    Write-Host ""
    Write-Host "  2. Move Whisper onto the GPU in server/asr.py:" -ForegroundColor White
    Write-Host '       WhisperModel(model_size, device="cuda", compute_type="float16")' -ForegroundColor Gray
    Write-Host "     Requires the CUDA build of ctranslate2 plus cuDNN 9." -ForegroundColor White
} else {
    Write-Host ""
    Write-Host "  No CUDA GPU available, this box is CPU-only." -ForegroundColor White
    Write-Host ""
    Write-Host "  Highest-value CPU changes:" -ForegroundColor White
    Write-Host "  1. Try a smaller LLM. gemma3:4b is the dominant cost per turn;" -ForegroundColor White
    Write-Host "     qwen2.5:1.5b-instruct or llama3.2:3b answer these short" -ForegroundColor White
    Write-Host "     receptionist questions well at a fraction of the latency:" -ForegroundColor White
    Write-Host "       ollama pull qwen2.5:1.5b-instruct" -ForegroundColor Gray
    Write-Host "     then set model = qwen2.5:1.5b-instruct in server/config.ini" -ForegroundColor Gray
    Write-Host "  2. Keep whisper model_size at base.en or drop to tiny.en." -ForegroundColor White
    Write-Host "  3. Watch the [timing] line in the server log to see which" -ForegroundColor White
    Write-Host "     phase actually dominates before changing anything else." -ForegroundColor White
}
Write-Host ""

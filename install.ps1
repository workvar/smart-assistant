# ============================================================
# Maya AI Receptionist - Server Installer (PowerShell)
# ============================================================
# Run from PowerShell:
#   Set-ExecutionPolicy -Scope Process Bypass; .\install.ps1
# ============================================================
$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

Write-Host "============================================"
Write-Host "  Maya AI Receptionist -- Server Setup"
Write-Host "============================================"

# --- Check Python ---
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python not found on PATH. Install Python 3.10+ and tick 'Add to PATH'."
    exit 1
}
python --version

# --- [1/3] venv ---
Write-Host "`n[1/3] Creating Python virtual environment..."
if (Test-Path venv) { Remove-Item -Recurse -Force venv }
python -m venv venv
. .\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip wheel setuptools

# --- [2/3] dependencies ---
Write-Host "`n[2/3] Installing Python dependencies..."
pip install -r requirements.txt

# --- [3/3] Ollama health check ---
Write-Host "`n[3/3] Checking Ollama on http://localhost:11434 ..."
try {
    $resp = Invoke-RestMethod -Uri 'http://localhost:11434/api/tags' -TimeoutSec 3
    Write-Host "Ollama OK. Models:"
    $resp.models | ForEach-Object { Write-Host " - $($_.name)" }
} catch {
    Write-Warning "Ollama not reachable on port 11434. Start it before running the server."
}

Write-Host "`n============================================"
Write-Host "  Server installation complete!"
Write-Host ""
Write-Host "  1. Edit config.ini -- set OLLAMA host/port/model"
Write-Host "  2. Edit college_context.txt with your college info"
Write-Host "  3. Run: .\run.ps1"
Write-Host ""
Write-Host "  Health check: http://localhost:8000/health"
Write-Host "============================================"

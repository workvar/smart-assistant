# ============================================================
# Maya AI Receptionist -- Server Launcher (PowerShell)
# ============================================================
# Usage:  .\scripts\run.ps1
# ============================================================
$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -Path $RepoRoot

if (-not (Test-Path .\venv\Scripts\Activate.ps1)) {
    Write-Error "Virtual environment not found. Run .\scripts\setup.ps1 first."
    exit 1
}

. .\venv\Scripts\Activate.ps1
python server.py @args

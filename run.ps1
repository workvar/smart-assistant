# ============================================================
# Maya AI Receptionist -- Server Launcher (PowerShell)
# ============================================================
# Usage: .\run.ps1
# ============================================================
$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

if (-not (Test-Path .\venv\Scripts\Activate.ps1)) {
    Write-Error "Virtual environment not found. Run install.ps1 first."
    exit 1
}

. .\venv\Scripts\Activate.ps1
python server.py @args

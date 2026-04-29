@echo off
REM ============================================================
REM Maya AI Receptionist - Server Installer (Windows / Server)
REM ============================================================
REM Run on the machine where Ollama is installed.
REM Requires: Python 3.10+ on PATH
REM ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================
echo   Maya AI Receptionist -- Server Setup
echo ============================================

REM --- Check Python ---
where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found on PATH.
    echo Install from https://www.python.org/downloads/ and tick "Add Python to PATH".
    exit /b 1
)
for /f "tokens=*" %%v in ('python --version') do echo %%v

REM --- [1/3] venv ---
echo.
echo [1/3] Creating Python virtual environment...
if exist venv rmdir /s /q venv
python -m venv venv
if errorlevel 1 ( echo ERROR: venv creation failed. & exit /b 1 )
call venv\Scripts\activate.bat
python -m pip install --upgrade pip wheel setuptools

REM --- [2/3] dependencies ---
echo.
echo [2/3] Installing Python dependencies...
pip install -r requirements.txt
if errorlevel 1 ( echo ERROR: pip install failed. & exit /b 1 )

REM --- [3/3] Ollama health check ---
echo.
echo [3/3] Checking Ollama on http://localhost:11434 ...
python -c "import urllib.request,sys,json; r=urllib.request.urlopen('http://localhost:11434/api/tags',timeout=3); d=json.loads(r.read()); print('Ollama OK. Models:'); [print(' -',m['name']) for m in d.get('models',[])]" 2>nul
if errorlevel 1 (
    echo WARNING: Ollama not reachable on port 11434.
    echo Start Ollama before running the server.
)

echo.
echo ============================================
echo   Server installation complete!
echo.
echo   1. Edit config.ini -- set OLLAMA host/port/model
echo   2. Edit college_context.txt with your college info
echo   3. Run: run.bat
echo.
echo   Health check: http://localhost:8000/health
echo ============================================
endlocal

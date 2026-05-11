@echo off
REM ============================================================
REM Maya AI Receptionist - Client Installer (Windows / Server)
REM ============================================================
REM Requires: Python 3.10 - 3.13 on PATH
REM           https://www.python.org/downloads/windows/
REM ============================================================

setlocal enabledelayedexpansion
cd /d "%~dp0.."

echo ============================================
echo   Maya AI Receptionist -- Windows Setup
echo ============================================
echo.

REM --- Check Python ---
where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found on PATH.
    echo Install from https://www.python.org/downloads/ and tick "Add Python to PATH".
    exit /b 1
)

for /f "tokens=*" %%v in ('python -c "import sys;print(sys.version_info.major*100+sys.version_info.minor)"') do set PYVER=%%v
for /f "tokens=*" %%v in ('python --version') do echo %%v

REM --- Check curl (Win10 1803+ / Server 2019+ ship with it) ---
where curl >nul 2>&1
if errorlevel 1 (
    echo ERROR: curl.exe not found. Install curl or upgrade to Server 2019+.
    exit /b 1
)

REM --- [1/5] venv ---
echo.
echo [1/5] Creating Python virtual environment...
if exist venv rmdir /s /q venv
python -m venv venv
if errorlevel 1 ( echo ERROR: venv creation failed. & exit /b 1 )
call venv\Scripts\activate.bat
python -m pip install --upgrade pip wheel setuptools

REM --- [2/5] PyAudio ---
echo.
echo [2/5] Installing PyAudio (PortAudio binding)...
pip install PyAudio>=0.2.14
if errorlevel 1 (
    echo PyAudio wheel install failed. Trying pipwin fallback...
    pip install pipwin >nul 2>&1
    pipwin install pyaudio
    if errorlevel 1 (
        echo.
        echo Could not install PyAudio automatically.
        echo Manual fix: download a matching .whl from
        echo   https://github.com/intxcc/pyaudio_portaudio/releases
        echo Then run:  pip install PyAudio-^<version^>.whl
        exit /b 1
    )
)

REM --- [3/5] openwakeword (ONNX backend on Python 3.13+) ---
echo.
echo [3/5] Installing openwakeword...
if !PYVER! GEQ 313 (
    echo Python ^>=3.13 detected -- using --no-deps ^(ONNX backend^)
    pip install openwakeword==0.6.0 --no-deps
) else (
    pip install openwakeword==0.6.0
)

REM --- [4/5] Remaining requirements ---
echo.
echo [4/5] Installing remaining Python packages...
pip install -r requirements.txt
if errorlevel 1 ( echo ERROR: pip install -r requirements.txt failed. & exit /b 1 )

REM --- [5/5] Models + Piper voice ---
echo.
echo [5/5] Downloading wake-word, Whisper and Piper models...
python -c "import openwakeword.utils as u; u.download_models(); print('openWakeWord ready.')"
python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8'); print('Whisper base ready.')"

if not exist voices mkdir voices
set VOICE_BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium
if not exist voices\en_US-amy-medium.onnx (
    curl -L -o voices\en_US-amy-medium.onnx %VOICE_BASE%/en_US-amy-medium.onnx
)
if not exist voices\en_US-amy-medium.onnx.json (
    curl -L -o voices\en_US-amy-medium.onnx.json %VOICE_BASE%/en_US-amy-medium.onnx.json
)

echo.
echo ============================================
echo   Installation complete!
echo.
echo   1. Edit config.ini -- set SERVER host and port
echo   2. List mics:  run.bat --list-devices
echo   3. Start:      run.bat
echo.
echo   Auto-start on login: drop run.bat in shell:startup
echo ============================================
endlocal

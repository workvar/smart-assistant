@echo off
REM ============================================================
REM Maya AI Receptionist - Client Installer (Windows)
REM ============================================================
REM Requires: Python 3.10+ installed and on PATH
REM           https://www.python.org/downloads/windows/
REM
REM Run this file by double-clicking it, or from a terminal:
REM   install.bat
REM ============================================================

setlocal enabledelayedexpansion

echo ============================================
echo   Maya AI Receptionist -- Windows Setup
echo ============================================
echo.

REM --- Check Python ---
where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found on PATH.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    echo Make sure to tick "Add Python to PATH" during installation.
    pause
    exit /b 1
)

for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo Python version: %PYVER%

REM --- Create virtual environment ---
echo.
echo [1/4] Creating Python virtual environment...
python -m venv venv
if errorlevel 1 (
    echo ERROR: Could not create virtual environment.
    pause
    exit /b 1
)
call venv\Scripts\activate.bat
python -m pip install --upgrade pip wheel

REM --- Install pipwin for PyAudio binary ---
echo.
echo [2/4] Installing PyAudio (requires pre-built binary on Windows)...
pip install pipwin
pipwin install pyaudio
if errorlevel 1 (
    echo.
    echo WARNING: pipwin failed to install PyAudio.
    echo Trying alternative method (unofficial binary wheel)...
    pip install pyaudio --find-links https://github.com/intxcc/pyaudio_portaudio/releases || (
        echo.
        echo Could not install PyAudio automatically.
        echo Manual fix: download the correct .whl from
        echo   https://www.lfd.uci.edu/~gohlke/pythonlibs/#pyaudio
        echo Then run:  pip install PyAudio-xxx.whl
    )
)

REM --- Install remaining Python packages ---
echo.
echo [3/4] Installing Python packages...
REM Skip PyAudio line since we installed it above
pip install ^
    openwakeword==0.6.0 ^
    onnxruntime==1.17.1 ^
    faster-whisper==1.0.3 ^
    pyttsx3==2.90 ^
    requests==2.31.0 ^
    numpy==1.26.4

REM --- Download openWakeWord models ---
echo.
echo [4/4] Downloading openWakeWord models and Whisper base model...
python -c "import openwakeword; openwakeword.utils.download_models(); print('openWakeWord models ready.')"
python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8'); print('Whisper base model ready.')"

echo.
echo ============================================
echo   Installation complete!
echo.
echo   Next steps:
echo   1. Edit config.ini -- set SERVER host and port
echo   2. Find your microphone:
echo        run.bat --list-devices
echo   3. Run Maya:
echo        run.bat
echo.
echo   To start Maya automatically on Windows login,
echo   add run.bat to your Startup folder:
echo     Win + R  -->  shell:startup
echo ============================================
pause

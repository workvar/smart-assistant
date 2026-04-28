@echo off
REM ============================================================
REM Maya AI Receptionist -- Launch Script (Windows)
REM ============================================================
REM Usage:
REM   run.bat                    -- start Maya normally
REM   run.bat --list-devices     -- show available microphones
REM   run.bat --test-tts         -- verify text-to-speech
REM   run.bat --config my.ini    -- use a custom config file
REM ============================================================

setlocal

set SCRIPT_DIR=%~dp0
set VENV=%SCRIPT_DIR%venv

if not exist "%VENV%\Scripts\activate.bat" (
    echo Virtual environment not found.
    echo Run install.bat first.
    pause
    exit /b 1
)

call "%VENV%\Scripts\activate.bat"
cd /d "%SCRIPT_DIR%"
python client.py %*

@echo off
REM ============================================================
REM Maya AI Receptionist -- Launch Script (Windows / Server)
REM ============================================================
REM Usage:
REM   run.bat                    -- start Maya
REM   run.bat --list-devices     -- list microphones
REM   run.bat --test-tts         -- verify text-to-speech
REM   run.bat --config my.ini    -- custom config file
REM ============================================================
setlocal
cd /d "%~dp0.."

set VENV=%cd%\venv

if not exist "%VENV%\Scripts\activate.bat" (
    echo Virtual environment not found at "%VENV%".
    echo Run scripts\install.bat first.
    exit /b 1
)

call "%VENV%\Scripts\activate.bat"
python client.py %*
endlocal

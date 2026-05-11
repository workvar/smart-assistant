@echo off
REM ============================================================
REM  Maya AI - pre-render fixed phrases to voice_cache\ (Windows)
REM ============================================================
REM  Run once after install, and again whenever phrases.py changes:
REM
REM     prerender_voices.bat
REM     prerender_voices.bat --force
REM     prerender_voices.bat --clean
REM     prerender_voices.bat --list
REM
REM  The rendered WAVs persist across reboots, so client.py boots
REM  instantly instead of waiting on Piper for every utterance.
REM ============================================================

setlocal

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "PROJECT_DIR=%%~fI"
set "VENV=%PROJECT_DIR%\venv"

if not exist "%VENV%\Scripts\activate.bat" (
    echo Virtual environment not found at: %VENV%
    echo Run script\install.bat first.
    exit /b 1
)

call "%VENV%\Scripts\activate.bat"
cd /d "%PROJECT_DIR%"
python prerender_voices.py %*
set EXITCODE=%ERRORLEVEL%

endlocal & exit /b %EXITCODE%

@echo off
REM ============================================================
REM  Maya AI - RGB LED health test (Windows / dev box)
REM ============================================================
REM  Real LED hardware lives on the Raspberry Pi only. On Windows
REM  the controller falls back to a no-op stub: this script will
REM  still walk through every state and print log lines, but no
REM  pixels will light. Use it to verify the script + config load
REM  cleanly before flashing to the Pi.
REM
REM  Usage:
REM     RGBtest.bat
REM     RGBtest.bat --num-pixels 60
REM     RGBtest.bat --num-pixels n
REM     RGBtest.bat --hold 1.5 --anim 3
REM ============================================================

setlocal

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "PROJECT_DIR=%%~fI"
set "VENV=%PROJECT_DIR%\venv"

if not exist "%VENV%\Scripts\activate.bat" (
    echo Virtual environment not found at: %VENV%
    echo Run script\install.bat first, then script\setup_leds.bat, then re-run this script.
    exit /b 1
)

call "%VENV%\Scripts\activate.bat"
cd /d "%PROJECT_DIR%"
python rgb_test.py %*
set EXITCODE=%ERRORLEVEL%

endlocal & exit /b %EXITCODE%

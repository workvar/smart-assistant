@echo off
REM ============================================================
REM Maya AI Receptionist -- Server Launcher (Windows / Server)
REM ============================================================
REM Usage:
REM   run.bat                 -- start the FastAPI server
REM   run.bat --reload        -- (dev) reload on file change
REM ============================================================
setlocal
cd /d "%~dp0"

set VENV=%~dp0venv

if not exist "%VENV%\Scripts\activate.bat" (
    echo Virtual environment not found at "%VENV%".
    echo Run install.bat first.
    exit /b 1
)

call "%VENV%\Scripts\activate.bat"
python server.py %*
endlocal

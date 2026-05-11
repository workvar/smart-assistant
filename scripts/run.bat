@echo off
REM ============================================================
REM Maya AI Receptionist -- Server Launcher (Windows)
REM ============================================================
REM Usage:
REM   scripts\run.bat                 -- start the FastAPI server
REM   scripts\run.bat --reload        -- (dev) reload on file change
REM ============================================================
setlocal
set SCRIPT_DIR=%~dp0
pushd "%SCRIPT_DIR%.."
set REPO_ROOT=%CD%

set VENV=%REPO_ROOT%\venv

if not exist "%VENV%\Scripts\activate.bat" (
    echo Virtual environment not found at "%VENV%".
    echo Run scripts\setup.ps1 first.
    popd
    exit /b 1
)

call "%VENV%\Scripts\activate.bat"
python server.py %*
popd
endlocal

@echo off
REM ============================================================
REM Smart Assistant -- Server Launcher (Windows)
REM ============================================================
REM Usage:
REM   scripts\run.bat                 -- start the FastAPI server
REM   scripts\run.bat --config other.ini  -- use another config file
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
python -m app %*
popd
endlocal

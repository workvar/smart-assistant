@echo off
REM Start the Maya server (Windows).
setlocal

cd /d "%~dp0"

if not exist venv (
    echo venv missing. Run createVirtualEnv.bat first.
    exit /b 1
)

call venv\Scripts\activate.bat
python server.py %*
endlocal

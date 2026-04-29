@echo off
REM ============================================================
REM Pull the Ollama model defined in config.ini ([OLLAMA] model)
REM ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

set DEFAULT_MODEL=timHan/llama3.2korean3B4QKM
set MODEL=%DEFAULT_MODEL%

REM Parse config.ini with Python (avoids fragile batch INI parsing).
if exist config.ini (
    where python >nul 2>&1
    if not errorlevel 1 (
        for /f "usebackq tokens=*" %%M in (`python -c "import configparser,sys;c=configparser.ConfigParser();c.read('config.ini');print(c.get('OLLAMA','model',fallback='%DEFAULT_MODEL%').strip())"`) do set MODEL=%%M
    )
)

where ollama >nul 2>&1
if errorlevel 1 (
    echo ERROR: ollama CLI not found. Install from https://ollama.com first.
    exit /b 1
)

echo Pulling Ollama model: !MODEL!
ollama pull !MODEL!
if errorlevel 1 (
    echo ERROR: ollama pull failed.
    exit /b 1
)

echo.
echo Done. Verify with:  ollama list
endlocal

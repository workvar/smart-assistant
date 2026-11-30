@echo off
REM ============================================================
REM  Smart Assistant - fetch Ollama models (Windows)
REM ============================================================
REM  Pulls the chat + embedding models named in config.ini so the
REM  server has everything it needs before first launch. Safe to
REM  re-run; "ollama pull" is a no-op when already current.
REM
REM  Usage:
REM     fetch_ollama_model.bat                 read both models from config.ini
REM     fetch_ollama_model.bat llama3.1        override the chat model
REM ============================================================
setlocal

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "REPO_ROOT=%%~fI"
cd /d "%REPO_ROOT%"

set "DEFAULT_MODEL=gemma3:4b"
set "DEFAULT_EMBED=nomic-embed-text"

REM Chat model: first arg overrides config.ini.
if not "%~1"=="" (
    set "MODEL=%~1"
) else (
    for /f "delims=" %%M in ('python -c "import configparser;c=configparser.ConfigParser();c.read('config.ini');print(c.get('OLLAMA','model',fallback='%DEFAULT_MODEL%').strip())" 2^>nul') do set "MODEL=%%M"
)
if not defined MODEL set "MODEL=%DEFAULT_MODEL%"

for /f "delims=" %%E in ('python -c "import configparser;c=configparser.ConfigParser();c.read('config.ini');print(c.get('RAG','embed_model',fallback='%DEFAULT_EMBED%').strip())" 2^>nul') do set "EMBED_MODEL=%%E"
if not defined EMBED_MODEL set "EMBED_MODEL=%DEFAULT_EMBED%"

echo ============================================
echo   Smart Assistant - Ollama model fetch
echo   chat model : %MODEL%
echo   embed model: %EMBED_MODEL%
echo ============================================

where ollama >nul 2>&1
if errorlevel 1 (
    echo ERROR: ollama CLI not found on PATH. Install from https://ollama.com then re-run.
    endlocal & exit /b 1
)

echo.
echo Pulling chat model: %MODEL%
ollama pull %MODEL%

echo.
echo Pulling embed model: %EMBED_MODEL%
ollama pull %EMBED_MODEL%

echo.
echo Done. Verify with: ollama list
endlocal & exit /b 0

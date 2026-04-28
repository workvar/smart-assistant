@echo off
REM Pull the Ollama model defined in config.ini ([OLLAMA] model = ...).
setlocal enabledelayedexpansion

cd /d "%~dp0"

set DEFAULT_MODEL=timHan/llama3.2korean3B4QKM
set MODEL=

if exist config.ini (
    set IN_SECTION=0
    for /f "usebackq tokens=* delims=" %%L in ("config.ini") do (
        set "LINE=%%L"
        if /I "!LINE!"=="[OLLAMA]" set IN_SECTION=1 & goto :continue
        echo !LINE! | findstr /B "[" >nul && set IN_SECTION=0
        if !IN_SECTION!==1 (
            for /f "tokens=1,* delims==" %%A in ("!LINE!") do (
                set "KEY=%%A"
                set "VAL=%%B"
                set "KEY=!KEY: =!"
                if /I "!KEY!"=="model" (
                    for /f "tokens=* delims= " %%V in ("!VAL!") do set "MODEL=%%V"
                )
            )
        )
        :continue
    )
)

if "!MODEL!"=="" set MODEL=%DEFAULT_MODEL%

where ollama >nul 2>nul
if errorlevel 1 (
    echo ollama CLI not found. Install from https://ollama.com first.
    exit /b 1
)

echo Pulling Ollama model: !MODEL!
ollama pull !MODEL!

echo.
echo Done. Verify with:  ollama list
endlocal

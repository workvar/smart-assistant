@echo off
REM ============================================================
REM Download every TTS asset the server needs:
REM   * Kokoro ONNX model + voices pack (English, natural prosody, af_heart)
REM   * Piper Hindi voice               (hi_IN-priyamvada-medium, female)
REM
REM Re-running this is safe — files that already exist are skipped.
REM Requires curl (bundled with Windows 10+).
REM ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

if not exist "voices" mkdir "voices"

set KOKORO_BASE=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
REM Hindi female voice (priyamvada). Was male pratham — switched so both
REM English (Kokoro af_heart) and Hindi share a female voice.
set PIPER_HI_BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium

where curl >nul 2>&1
if errorlevel 1 (
    echo ERROR: curl not found. Windows 10+ ships with curl by default.
    echo If you're on an older Windows, install curl or use install_voices.sh in WSL.
    exit /b 1
)

echo.
echo Downloading Kokoro 82M ONNX (~310 MB) ...
call :fetch "%KOKORO_BASE%/kokoro-v1.0.onnx" "voices\kokoro-v1.0.onnx"
if errorlevel 1 goto :fail
call :fetch "%KOKORO_BASE%/voices-v1.0.bin"  "voices\voices-v1.0.bin"
if errorlevel 1 goto :fail

echo.
echo Downloading Piper Hindi voice (hi_IN-priyamvada-medium, female) ...
call :fetch "%PIPER_HI_BASE%/hi_IN-priyamvada-medium.onnx"      "voices\hi_IN-priyamvada-medium.onnx"
if errorlevel 1 goto :fail
call :fetch "%PIPER_HI_BASE%/hi_IN-priyamvada-medium.onnx.json" "voices\hi_IN-priyamvada-medium.onnx.json"
if errorlevel 1 goto :fail

echo.
echo Done. Files in voices\:
dir /b "voices"
endlocal
exit /b 0

:fetch
REM %~1 = url, %~2 = output path
if exist "%~2" (
    echo   [skip] %~2 already present
    exit /b 0
)
echo   [get ] %~1
curl -L --fail --progress-bar -o "%~2" "%~1"
exit /b %errorlevel%

:fail
echo.
echo ERROR: download failed. Re-run the script to retry — already-downloaded files are skipped.
endlocal
exit /b 1

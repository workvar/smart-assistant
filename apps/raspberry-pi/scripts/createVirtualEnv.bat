@echo off
REM ============================================================
REM Bootstrap a Python venv for the Maya AI client (Windows).
REM Usage:  createVirtualEnv.bat
REM ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0.."

set VENV_DIR=venv

if exist %VENV_DIR% (
    echo Removing existing %VENV_DIR% ...
    rmdir /s /q %VENV_DIR%
)

echo Creating venv...
python -m venv %VENV_DIR%
if errorlevel 1 (
    echo Failed to create venv. Is Python on PATH?
    exit /b 1
)

call %VENV_DIR%\Scripts\activate.bat
python -m pip install --upgrade pip wheel setuptools

REM Detect Python version. 3.13+ -> openwakeword --no-deps (ONNX backend).
for /f "tokens=*" %%v in ('python -c "import sys;print(sys.version_info.major*100+sys.version_info.minor)"') do set PYVER=%%v

if !PYVER! GEQ 313 (
    echo Python ^>=3.13 detected -- installing openwakeword --no-deps ^(ONNX backend^)
    pip install openwakeword==0.6.0 --no-deps
) else (
    pip install openwakeword==0.6.0
)

pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: requirements install failed.
    exit /b 1
)

echo Downloading openwakeword preprocessor models (ONNX)...
python -c "import openwakeword.utils as u; u.download_models()"

echo Downloading Piper voice (en_US-amy-medium)...
where curl >nul 2>&1
if errorlevel 1 (
    echo WARNING: curl.exe not found -- skipping voice download.
    echo Manually download from:
    echo   https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/amy/medium
    echo and place into the 'voices' folder.
) else (
    if not exist voices mkdir voices
    set VOICE_BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium
    if not exist voices\en_US-amy-medium.onnx (
        curl -L -o voices\en_US-amy-medium.onnx !VOICE_BASE!/en_US-amy-medium.onnx
    )
    if not exist voices\en_US-amy-medium.onnx.json (
        curl -L -o voices\en_US-amy-medium.onnx.json !VOICE_BASE!/en_US-amy-medium.onnx.json
    )
)

echo.
echo Done. Activate with:  %VENV_DIR%\Scripts\activate.bat
endlocal

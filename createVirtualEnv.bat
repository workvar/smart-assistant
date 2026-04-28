@echo off
REM Bootstrap a Python venv for the Maya AI client (Windows).
REM Usage:  createVirtualEnv.bat
setlocal

cd /d "%~dp0"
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

python -m pip install --upgrade pip wheel

REM Detect Python version. 3.13+ -> openwakeword --no-deps (ONNX backend).
for /f "tokens=*" %%v in ('python -c "import sys;print(sys.version_info.major*100+sys.version_info.minor)"') do set PYVER=%%v

if %PYVER% GEQ 313 (
    echo Python ^>=3.13 detected -- installing openwakeword --no-deps ^(ONNX backend^)
    pip install openwakeword==0.6.0 --no-deps
) else (
    pip install openwakeword==0.6.0
)

pip install -r requirements.txt

echo Downloading openwakeword preprocessor models (ONNX)...
python -c "import openwakeword.utils as u; u.download_models()"

echo Downloading Piper voice (en_US-amy-medium)...
if not exist voices mkdir voices
set VOICE_BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium
if not exist voices\en_US-amy-medium.onnx ^
    curl -L -o voices\en_US-amy-medium.onnx %VOICE_BASE%/en_US-amy-medium.onnx
if not exist voices\en_US-amy-medium.onnx.json ^
    curl -L -o voices\en_US-amy-medium.onnx.json %VOICE_BASE%/en_US-amy-medium.onnx.json

echo.
echo Done. Activate with:  %VENV_DIR%\Scripts\activate.bat
endlocal

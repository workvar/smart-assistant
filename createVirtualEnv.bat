@echo off
REM ============================================================
REM Create the Maya server venv and install dependencies (Windows)
REM ============================================================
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
python -m pip install --upgrade pip wheel setuptools

pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: requirements install failed.
    exit /b 1
)

echo.
echo Done. Activate with:  %VENV_DIR%\Scripts\activate.bat
echo Pull the Ollama model: install_ollama_model.bat
echo Run the server:        run.bat
endlocal

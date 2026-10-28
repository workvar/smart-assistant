@echo off
REM ============================================================
REM  Maya AI - train a custom wake-word model (Windows)
REM ============================================================
REM  Trains an openWakeWord ONNX model from one or more sound-alike
REM  phrases. Pass the wake phrase(s) as the first argument, comma-
REM  separated (quote it) - training on several variants makes
REM  detection far more robust to accent and TTS prosody.
REM
REM     train_wake_word.bat "Hello Maya"
REM     train_wake_word.bat "Hello Maya,Hi Maya,Hey Maya"
REM     train_wake_word.bat "Hello Maya" --output hello_maya.onnx
REM     train_wake_word.bat "Hello Maya" --test-only
REM
REM  Output defaults to <first_phrase_snake_case>.onnx in the project
REM  root. Point config.ini [WAKE_WORD] model= at it once trained.
REM ============================================================

setlocal

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "PROJECT_DIR=%%~fI"
set "VENV=%PROJECT_DIR%\venv"

if "%~1"=="" (
    echo Usage: train_wake_word.bat "Phrase1,Phrase2,..." [extra flags]
    echo Example: train_wake_word.bat "Hello Maya,Hi Maya"
    endlocal & exit /b 1
)

if not exist "%VENV%\Scripts\activate.bat" (
    echo Virtual environment not found at: %VENV%
    echo Run scripts\install.bat first.
    endlocal & exit /b 1
)

REM First argument is the comma-separated wake phrase(s); the rest are
REM forwarded to the trainer untouched.
set "PHRASES=%~1"
shift

REM Rebuild the remaining args (after shift, %1 is the original 2nd arg).
set "EXTRA="
:collect
if "%~1"=="" goto done
set "EXTRA=%EXTRA% %1"
shift
goto collect
:done

call "%VENV%\Scripts\activate.bat"
cd /d "%PROJECT_DIR%"
python train_wake_word.py --phrase "%PHRASES%"%EXTRA%
set EXITCODE=%ERRORLEVEL%

endlocal & exit /b %EXITCODE%

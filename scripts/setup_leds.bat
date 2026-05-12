@echo off
REM ============================================================
REM  Maya AI - Addressable RGB LED Setup (Windows / dev box)
REM ============================================================
REM  Addressable LED hardware needs a Raspberry Pi - this script
REM  cannot drive real LEDs on Windows. It installs the Python
REM  libraries into the venv so led_controller.py imports cleanly
REM  during dev work; at runtime it falls back to a no-op stub.
REM
REM  Run AFTER install.sh / install.bat has created the venv:
REM      setup_leds.bat
REM
REM  For real LED hardware run setup_leds.sh on the Raspberry Pi.
REM ============================================================

setlocal

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "PROJECT_DIR=%%~fI"
set "VENV=%PROJECT_DIR%\venv"

echo ============================================================
echo   Maya AI - LED setup (Windows)
echo ============================================================

if not exist "%VENV%\Scripts\activate.bat" (
    echo.
    echo   Virtual environment not found at: %VENV%
    echo   Run the project's install step first.
    exit /b 1
)

echo.
echo Note: addressable LED hardware requires a Raspberry Pi.
echo This script only installs the Python deps so the LED
echo controller imports without errors during local dev.
echo.
echo For .mp3 easter-egg playback on Windows, install mpg123
echo manually (https://www.mpg123.de/) and put it on PATH.
echo.

call "%VENV%\Scripts\activate.bat"

echo Verifying Python LED libraries in venv...
REM install.bat now pulls these in via requirements.txt; this is a
REM safety net for repos that haven't been re-installed yet.
python -m pip install --upgrade --quiet ^
    adafruit-circuitpython-neopixel-spi ^
    adafruit-blinka
if errorlevel 1 (
    echo.
    echo   pip install failed. See output above.
    exit /b 1
)

python -c "import neopixel_spi" 2>nul
if errorlevel 1 (
    echo   WARNING: neopixel_spi import failed - expected on non-Pi machines.
) else (
    echo   OK: neopixel_spi import successful.
)

echo.
echo ============================================================
echo   Done.
echo ============================================================
echo.
echo Add to config.ini:
echo     [LED]
echo     enabled    = true
echo     num_pixels = 8
echo     brightness = 0.3
echo.
echo     [HEALTH]
echo     check_interval = 600
echo.
echo Drop easter-egg songs into:  %PROJECT_DIR%\media\
echo     party.mp3    - "It's party time"
echo     birthday.mp3 - "Sing happy birthday"
echo.

endlocal

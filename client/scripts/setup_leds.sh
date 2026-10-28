#!/bin/bash
# ============================================================
# Maya AI — Addressable RGB LED Setup (Raspberry Pi)
# ============================================================
# Wires up everything led_controller.py needs:
#   1. Enables the SPI interface (used to drive WS2812 over GPIO 10)
#   2. Installs mpg123 (for media_player.py easter-egg .mp3 playback)
#   3. Installs the Python LED libraries into the existing venv
#
# Run AFTER install.sh has created the venv:
#     chmod +x setup_leds.sh && ./setup_leds.sh
#
# Wiring (40-pin header):
#     LED Data In  →  GPIO 10  (pin 19)
#     LED 5V       →  pin 2 or pin 4
#     LED GND      →  pin 6
#   For >5 LEDs use an external 5V supply with common ground.
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV="$PROJECT_DIR/venv"

echo "============================================================"
echo "  Maya AI — LED setup"
echo "============================================================"

# ---------- 1. SPI interface ----------
echo
echo "[1/3] Enabling SPI interface..."
if command -v raspi-config >/dev/null 2>&1; then
    sudo raspi-config nonint do_spi 0
    echo "      SPI enabled (a reboot may be required if it wasn't already on)."
else
    echo "      raspi-config not found — skipping. Enable SPI manually:"
    echo "        Add  dtparam=spi=on  to /boot/config.txt and reboot."
fi

# ---------- 2. System packages ----------
echo
echo "[2/3] Installing mpg123 (for .mp3 easter-egg playback)..."
if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -qq
    sudo apt-get install -y mpg123
else
    echo "      apt-get not found — install mpg123 by hand for .mp3 support."
fi

# ---------- 3. Python libraries ----------
echo
echo "[3/3] Verifying Python LED libraries in venv..."
if [ ! -d "$VENV" ]; then
    echo "      Virtual environment not found at: $VENV"
    echo "      Run script/install.sh first."
    exit 1
fi

# shellcheck source=/dev/null
source "$VENV/bin/activate"

# install.sh now installs these via requirements.txt; this is a
# safety net for repos that haven't been re-installed since the
# requirements were updated.
pip install --upgrade --quiet \
    adafruit-circuitpython-neopixel-spi \
    adafruit-blinka

python - <<'PY'
import sys
try:
    import neopixel_spi  # noqa: F401
    print("      OK: neopixel_spi import successful.")
except Exception as e:
    print(f"      WARNING: neopixel_spi import failed → {e}")
    sys.exit(0)  # don't fail the script on non-Pi machines
PY

echo
echo "============================================================"
echo "  Done."
echo "============================================================"
echo "Wiring:"
echo "    LED Data In → GPIO 10 (header pin 19)"
echo "    LED 5V      → header pin 2 or 4"
echo "    LED GND     → header pin 6"
echo
echo "Add to config.ini:"
echo "    [LED]"
echo "    enabled    = true"
echo "    num_pixels = 8"
echo "    brightness = 0.3"
echo
echo "    [HEALTH]"
echo "    check_interval = 600"
echo
echo "Drop your easter-egg songs into:  $PROJECT_DIR/media/"
echo "    party.mp3   — \"It's party time\""
echo "    birthday.mp3 — \"Sing happy birthday\""
echo
echo "Reboot if SPI was just enabled, then start Maya as usual."

#!/bin/bash
# Enable SPI and check the NeoPixel library (Raspberry Pi only).
set -e
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if command -v raspi-config >/dev/null 2>&1; then
    sudo raspi-config nonint do_spi 0
    echo "SPI enabled (reboot if it was off)."
else
    echo "raspi-config not found: add dtparam=spi=on to /boot/firmware/config.txt and reboot."
fi
"$PROJECT_DIR/venv/bin/python" -c "import neopixel_spi; print('neopixel_spi OK')" || true
echo "Wiring: Data In -> GPIO 10 (pin 19), 5V -> pin 2 or 4, GND -> pin 6"
echo "Test with: ./scripts/run.sh --led-test"

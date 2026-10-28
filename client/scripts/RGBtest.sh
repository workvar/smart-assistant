#!/bin/bash
# ============================================================
# Maya AI — RGB LED health test (Linux / Raspberry Pi)
# ============================================================
# Cycles the strip through solid R / G / B / W, the pulsing green
# "thinking" animation, the rainbow chase, and the birthday palette,
# so you can verify wiring + channel polarity before launching Maya.
#
# Usage:
#   ./RGBtest.sh
#   ./RGBtest.sh --num-pixels 60
#   ./RGBtest.sh --num-pixels n        # 300 — long-strip default
#   ./RGBtest.sh --hold 1.5 --anim 3   # shorter dwell per step
#
# Exits non-zero (1) if the LED hardware lib couldn't load — useful
# when wiring this into a CI / smoke-test pipeline.
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV="$PROJECT_DIR/venv"

if [ ! -d "$VENV" ]; then
    echo "Virtual environment not found at: $VENV"
    echo "Run script/install.sh first, then script/setup_leds.sh, then re-run this script."
    exit 1
fi

# shellcheck source=/dev/null
source "$VENV/bin/activate"
cd "$PROJECT_DIR"
exec python rgb_test.py "$@"

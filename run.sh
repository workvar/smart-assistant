#!/bin/bash
# ============================================================
# Maya AI Receptionist — Launch Script (Linux & macOS)
# ============================================================
# Usage:
#   ./run.sh                    # start Maya normally
#   ./run.sh --list-devices     # show available microphones
#   ./run.sh --test-tts         # verify text-to-speech
#   ./run.sh --config my.ini    # use a custom config file
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/venv"

if [ ! -d "$VENV" ]; then
    echo "Virtual environment not found."
    echo "Run install.sh first:  chmod +x install.sh && ./install.sh"
    exit 1
fi

source "$VENV/bin/activate"
cd "$SCRIPT_DIR"
exec python client.py "$@"

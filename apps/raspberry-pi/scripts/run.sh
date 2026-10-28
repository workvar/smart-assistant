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
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV="$PROJECT_DIR/venv"

if [ ! -d "$VENV" ]; then
    echo "Virtual environment not found at $VENV."
    echo "Run scripts/install.sh first:  chmod +x scripts/install.sh && ./scripts/install.sh"
    exit 1
fi

source "$VENV/bin/activate"
cd "$PROJECT_DIR"
exec python client.py "$@"

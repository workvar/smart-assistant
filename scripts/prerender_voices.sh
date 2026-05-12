#!/bin/bash
# ============================================================
# Maya AI — pre-render fixed phrases to voice_cache/ (Linux/Pi)
# ============================================================
# Run once after install, and again whenever phrases.py changes:
#
#   ./prerender_voices.sh
#   ./prerender_voices.sh --force     # re-render even if cached
#   ./prerender_voices.sh --clean     # remove orphan WAVs
#   ./prerender_voices.sh --list      # show what's cached, do nothing
#
# The rendered WAVs persist across reboots, so client.py boots
# instantly instead of waiting on Piper for every utterance.
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV="$PROJECT_DIR/venv"

if [ ! -d "$VENV" ]; then
    echo "Virtual environment not found at: $VENV"
    echo "Run script/install.sh first."
    exit 1
fi

# shellcheck source=/dev/null
source "$VENV/bin/activate"
cd "$PROJECT_DIR"
exec python prerender_voices.py "$@"

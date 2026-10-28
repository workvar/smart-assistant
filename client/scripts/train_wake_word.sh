#!/bin/bash
# ============================================================
# Maya AI — train a custom wake-word model (Linux/Pi & macOS)
# ============================================================
# Trains an openWakeWord ONNX model from one or more sound-alike
# phrases. Pass the wake phrase(s) as the first argument, comma-
# separated — training on several variants makes detection far more
# robust to accent and TTS prosody.
#
#   ./train_wake_word.sh "Hello Maya"
#   ./train_wake_word.sh "Hello Maya,Hi Maya,Hey Maya"
#   ./train_wake_word.sh "Hello Maya" --output hello_maya.onnx
#   ./train_wake_word.sh "Hello Maya" --test-only      # re-test existing model
#
# The output defaults to <first_phrase_snake_case>.onnx in the project
# root. Point config.ini [WAKE_WORD] model= at it once trained.
# Any extra flags after the phrases are forwarded to train_wake_word.py
# (--output, --n-positive, --n-negative, --threshold, --test-only, ...).
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV="$PROJECT_DIR/venv"

if [ -z "${1:-}" ] || [ "$1" = "-h" ] || [ "$1" = "--help" ]; then
    sed -n '2,22p' "$0"
    exit 0
fi

if [ ! -d "$VENV" ]; then
    echo "Virtual environment not found at: $VENV"
    echo "Run scripts/install.sh first."
    exit 1
fi

# First argument is the comma-separated wake phrase(s). Everything after
# it is passed through to the trainer untouched.
PHRASES="$1"
shift

# shellcheck source=/dev/null
source "$VENV/bin/activate"
cd "$PROJECT_DIR"
exec python train_wake_word.py --phrase "$PHRASES" "$@"

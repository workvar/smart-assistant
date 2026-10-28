#!/bin/bash
# Bootstrap a Python venv for the Maya AI client.
# Usage:  ./script/createVirtualEnv.sh
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"
VENV_DIR="venv"

# Recreate cleanly
if [ -d "$VENV_DIR" ]; then
    echo "Removing existing $VENV_DIR ..."
    rm -rf "$VENV_DIR"
fi

echo "Creating venv with $(python3 --version)"
python3 -m venv "$VENV_DIR"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

pip install --upgrade pip wheel

# Python 3.13+ has no tflite-runtime wheel, so install openwakeword
# without its hard tflite dep and use the ONNX backend.
PYVER="$(python3 -c 'import sys; print(sys.version_info.major*100+sys.version_info.minor)')"
if [ "$PYVER" -ge 313 ]; then
    echo "Python >=3.13 detected — installing openwakeword --no-deps (ONNX backend)"
    pip install openwakeword==0.6.0 --no-deps
else
    pip install openwakeword==0.6.0
fi

pip install -r requirements.txt

echo "Downloading openwakeword preprocessor models (ONNX)..."
python -c "import openwakeword.utils as u; u.download_models()" || \
    echo "WARNING: model download failed — run it manually after activating the venv."

echo "Downloading Piper voice (en_US-amy-medium)..."
mkdir -p voices
VOICE_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium"
[ -f voices/en_US-amy-medium.onnx ] || \
    curl -L -o voices/en_US-amy-medium.onnx "$VOICE_BASE/en_US-amy-medium.onnx"
[ -f voices/en_US-amy-medium.onnx.json ] || \
    curl -L -o voices/en_US-amy-medium.onnx.json "$VOICE_BASE/en_US-amy-medium.onnx.json"

echo
echo "Done. Activate with:  source $VENV_DIR/bin/activate"

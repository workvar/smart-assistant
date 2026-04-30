#!/bin/bash
# Create the Maya server venv and install dependencies.
# Usage:  ./createVirtualEnv.sh
set -e

cd "$(dirname "$0")"
VENV_DIR="venv"

if [ -d "$VENV_DIR" ]; then
    echo "Removing existing $VENV_DIR ..."
    rm -rf "$VENV_DIR"
fi

# Pick the newest available Python (skip the macOS system 3.9 by default).
PYTHON_BIN=""
for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PYTHON_BIN="$candidate"
        break
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "Error: no python3 interpreter found on PATH." >&2
    exit 1
fi

echo "Creating venv with $($PYTHON_BIN --version) ($(command -v "$PYTHON_BIN"))"
"$PYTHON_BIN" -m venv "$VENV_DIR"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

pip install --upgrade pip wheel
pip install -r requirements.txt

echo
echo "Done. Activate with:  source $VENV_DIR/bin/activate"
echo "Pull the Ollama model: ./install_ollama_model.sh"
echo "Run the server:        ./run.sh"

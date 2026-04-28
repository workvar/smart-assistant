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

echo "Creating venv with $(python3 --version)"
python3 -m venv "$VENV_DIR"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

pip install --upgrade pip wheel
pip install -r requirements.txt

echo
echo "Done. Activate with:  source $VENV_DIR/bin/activate"
echo "Pull the Ollama model: ./install_ollama_model.sh"
echo "Run the server:        ./run.sh"

#!/bin/bash
# Install the Maya device client: system audio libs, a venv, Python packages.
# Works on Raspberry Pi OS, Debian/Ubuntu and macOS.
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

echo "[1/3] System packages"
if [ "$(uname -s)" = "Linux" ]; then
    sudo apt-get update -qq
    sudo apt-get install -y python3-venv python3-dev portaudio19-dev libportaudio2
elif [ "$(uname -s)" = "Darwin" ]; then
    command -v brew >/dev/null || { echo "Install Homebrew first: https://brew.sh"; exit 1; }
    brew list portaudio >/dev/null 2>&1 || brew install portaudio
fi

echo "[2/3] Virtual environment"
[ -d venv ] || python3 -m venv venv
# shellcheck disable=SC1091
source venv/bin/activate
pip install --upgrade --quiet pip wheel

echo "[3/3] Python packages"
pip install --quiet -r requirements.txt

[ -f config.ini ] || { cp config.example.ini config.ini; echo "Created config.ini: set [SERVER] host."; }
echo "Done. Next: edit config.ini, then ./scripts/run.sh"

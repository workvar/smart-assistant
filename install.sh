#!/bin/bash
# ============================================================
# Maya AI Receptionist - Client Installer (Linux & macOS)
# ============================================================
# Raspberry Pi OS (Bookworm/64-bit), Ubuntu/Debian, macOS 12+
#
# Usage:
#   chmod +x install.sh && ./install.sh
# ============================================================

set -e

echo "============================================"
echo "  Maya AI Receptionist — Client Setup"
echo "============================================"

# --- Detect OS ---
OS="$(uname -s)"
ARCH="$(uname -m)"
echo "Detected: $OS / $ARCH"

# --- System dependencies ---
echo ""
echo "[1/5] Installing system dependencies..."

if [ "$OS" = "Linux" ]; then
    sudo apt-get update -qq
    sudo apt-get install -y \
        python3-pip \
        python3-venv \
        portaudio19-dev \
        libportaudio2 \
        espeak \
        espeak-ng \
        libespeak-ng-dev \
        ffmpeg \
        git \
        curl

elif [ "$OS" = "Darwin" ]; then
    # macOS — requires Homebrew (https://brew.sh)
    if ! command -v brew &>/dev/null; then
        echo "Homebrew not found. Installing..."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    fi
    brew install portaudio ffmpeg
    # pyttsx3 uses macOS NSSpeechSynthesizer natively — no extra TTS package needed.

else
    echo "Unsupported OS: $OS. Use install.bat on Windows."
    exit 1
fi

# --- Python virtual environment ---
echo ""
echo "[2/5] Creating Python virtual environment..."
python3 -m venv venv
# shellcheck disable=SC1091
source venv/bin/activate
pip install --upgrade pip wheel

# --- Python dependencies ---
echo ""
echo "[3/5] Installing Python packages..."

# On ARM Linux (Pi) we install tflite-runtime instead of onnxruntime for openWakeWord
if [ "$OS" = "Linux" ] && [[ "$ARCH" == arm* || "$ARCH" == aarch* ]]; then
    echo "ARM Linux detected — installing tflite-runtime for openWakeWord..."
    pip install -r requirements.txt
    # tflite-runtime wheel for ARM
    pip install tflite-runtime==2.14.0 || {
        echo "tflite-runtime pip install failed — trying alternative wheel..."
        pip install "https://github.com/google-coral/pycoral/releases/download/v2.0.0/tflite_runtime-2.5.0.post1-cp39-cp39-linux_aarch64.whl" || \
        echo "WARNING: tflite-runtime not installed. Set inference_framework = onnx in config.ini as a fallback."
    }
else
    echo "x86/macOS detected — using onnxruntime for openWakeWord..."
    pip install -r requirements.txt
fi

# --- Download openWakeWord models ---
echo ""
echo "[4/5] Downloading openWakeWord pre-trained models..."
python3 - <<'PYEOF'
import openwakeword
openwakeword.utils.download_models()
print("openWakeWord models downloaded.")
PYEOF

# --- Pre-download Whisper base model ---
echo ""
echo "[5/5] Pre-downloading Whisper 'base' model (~74 MB, one-time)..."
python3 - <<'PYEOF'
from faster_whisper import WhisperModel
WhisperModel("base", device="cpu", compute_type="int8")
print("Whisper 'base' model ready.")
PYEOF

echo ""
echo "============================================"
echo "  Installation complete!"
echo ""
echo "  Next steps:"
echo "  1. Edit config.ini — set SERVER host and port"
echo "  2. Activate the venv:  source venv/bin/activate"
echo "  3. Find your mic:      python client.py --list-devices"
echo "  4. Run Maya:           python client.py"
echo ""
if [ "$OS" = "Linux" ]; then
echo "  Auto-start on boot (Linux/Pi):"
echo "    sudo cp maya-client.service /etc/systemd/system/"
echo "    sudo systemctl enable maya-client && sudo systemctl start maya-client"
elif [ "$OS" = "Darwin" ]; then
echo "  Auto-start on login (macOS):"
echo "    Edit maya-client.plist — update the path to this folder"
echo "    cp maya-client.plist ~/Library/LaunchAgents/"
echo "    launchctl load ~/Library/LaunchAgents/maya-client.plist"
fi
echo "============================================"

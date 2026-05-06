#!/usr/bin/env bash
# ============================================================
# Maya AI Receptionist - Piper TTS Installer (macOS / Linux)
# ============================================================
# Installs the Piper binary, downloads the voice model used by
# the Pi clients, and runs a quick smoke test.
#
# Run from this directory:    ./install_piper.sh
# ============================================================
set -e
cd "$(dirname "$0")"

VOICE_NAME="en_US-amy-medium"
VOICES_DIR="voices"
HF_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium"
GH_BASE="https://github.com/rhasspy/piper/releases/latest/download"

echo "============================================"
echo "  Piper TTS Setup"
echo "============================================"

# --- [1/3] Detect platform & install piper -----------------
echo
echo "[1/3] Installing Piper binary..."

OS="$(uname -s)"
ARCH="$(uname -m)"

install_piper_macos() {
    if ! command -v brew >/dev/null 2>&1; then
        echo "ERROR: Homebrew is not installed."
        echo "Install Homebrew first:  https://brew.sh"
        exit 1
    fi
    brew list piper-tts >/dev/null 2>&1 || brew install piper-tts
}

install_piper_linux() {
    case "$ARCH" in
        x86_64|amd64)  asset="piper_linux_x86_64.tar.gz" ;;
        aarch64|arm64) asset="piper_linux_aarch64.tar.gz" ;;
        armv7l)        asset="piper_linux_armv7l.tar.gz" ;;
        *) echo "ERROR: unsupported architecture '$ARCH'"; exit 1 ;;
    esac
    tmp="$(mktemp -d)"
    echo "  -> downloading $asset"
    curl -fL --progress-bar -o "$tmp/piper.tar.gz" "$GH_BASE/$asset"
    sudo rm -rf /opt/piper
    sudo mkdir -p /opt/piper
    sudo tar -xzf "$tmp/piper.tar.gz" -C /opt/piper --strip-components=1
    sudo ln -sf /opt/piper/piper /usr/local/bin/piper
    rm -rf "$tmp"
}

if command -v piper >/dev/null 2>&1; then
    echo "  Piper already installed: $(command -v piper)"
else
    case "$OS" in
        Darwin) install_piper_macos ;;
        Linux)  install_piper_linux ;;
        *) echo "ERROR: unsupported OS '$OS' — use install_piper.ps1 on Windows."; exit 1 ;;
    esac
fi

piper --help >/dev/null 2>&1 || { echo "ERROR: 'piper' is not on PATH after install."; exit 1; }
echo "  OK: $(command -v piper)"

# --- [2/3] Download voice model ----------------------------
echo
echo "[2/3] Downloading voice model ($VOICE_NAME)..."
mkdir -p "$VOICES_DIR"

download_if_missing() {
    local url="$1" dest="$2"
    if [ -s "$dest" ]; then
        echo "  $(basename "$dest") already present — skipping."
    else
        echo "  -> $(basename "$dest")"
        curl -fL --progress-bar -o "$dest" "$url"
    fi
}

download_if_missing "$HF_BASE/$VOICE_NAME.onnx"      "$VOICES_DIR/$VOICE_NAME.onnx"
download_if_missing "$HF_BASE/$VOICE_NAME.onnx.json" "$VOICES_DIR/$VOICE_NAME.onnx.json"

# --- [3/3] Smoke test --------------------------------------
echo
echo "[3/3] Verifying with a synth test..."
test_wav="$(mktemp -t maya_piper_test.XXXXXX).wav"
echo "Hello from the Maya server" | piper \
    --model "$VOICES_DIR/$VOICE_NAME.onnx" \
    --output_file "$test_wav" >/dev/null 2>&1
if [ -s "$test_wav" ]; then
    bytes=$(wc -c < "$test_wav" | tr -d ' ')
    echo "  OK: produced $bytes-byte WAV at $test_wav"
else
    echo "ERROR: Piper did not produce a WAV. Check that the voice file is valid."
    exit 1
fi

cat <<EOF

============================================
  Piper TTS ready.
============================================
  Voice path (matches config.ini.example):
    voices/$VOICE_NAME.onnx

  When you next start server.py you should see:
    'Piper TTS ready (voice=$VOICE_NAME.onnx).'

  Test playback:
    afplay $test_wav        # macOS
    aplay  $test_wav        # Linux
============================================
EOF

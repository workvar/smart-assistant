#!/usr/bin/env bash
# ============================================================
# Smart Assistant, one-shot server setup (Linux & macOS)
# ============================================================
# Run from anywhere:
#   bash scripts/setup.sh
#
# Flags (all optional, combine freely):
#   --skip-venv      skip Python venv + pip install
#   --skip-piper     skip Piper TTS binary install
#   --skip-voices    skip voice model downloads (~400 MB)
#   --skip-ollama    skip Ollama model pull + health check
#   -h, --help       show this help
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

SKIP_VENV=0
SKIP_PIPER=0
SKIP_VOICES=0
SKIP_OLLAMA=0

usage() { sed -n '2,14p' "$0"; }

for arg in "$@"; do
    case "$arg" in
        --skip-venv)   SKIP_VENV=1 ;;
        --skip-piper)  SKIP_PIPER=1 ;;
        --skip-voices) SKIP_VOICES=1 ;;
        --skip-ollama) SKIP_OLLAMA=1 ;;
        -h|--help)     usage; exit 0 ;;
        *)             echo "Unknown flag: $arg" >&2; usage >&2; exit 2 ;;
    esac
done

step() { printf '\n=== %s ===\n' "$*"; }

OS="$(uname -s)"
ARCH="$(uname -m)"

echo "============================================"
echo "  Smart Assistant, Server Setup"
echo "  $(date)  |  $OS/$ARCH"
echo "============================================"

# ------------------------------------------------------------
# [1/4] Python venv + dependencies
# ------------------------------------------------------------
if [ "$SKIP_VENV" = 0 ]; then
    step "[1/4] Python virtual environment"
    PYTHON_BIN=""
    for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
        if command -v "$candidate" >/dev/null 2>&1; then
            PYTHON_BIN="$candidate"
            break
        fi
    done
    if [ -z "$PYTHON_BIN" ]; then
        echo "ERROR: no python3 interpreter found on PATH." >&2
        exit 1
    fi
    echo "Using $($PYTHON_BIN --version) ($(command -v "$PYTHON_BIN"))"

    if [ -d venv ]; then
        echo "Removing existing venv/"
        rm -rf venv
    fi
    "$PYTHON_BIN" -m venv venv
    # shellcheck disable=SC1091
    source venv/bin/activate
    pip install --upgrade pip wheel setuptools
    pip install -r requirements.txt
    pip install --no-deps "openwakeword==0.6.0"
    python -c "import openwakeword.utils as u; u.download_models()"
else
    step "[1/4] Python venv, SKIPPED"
fi

# ------------------------------------------------------------
# [2/4] Piper TTS binary (used for Hindi at runtime)
# ------------------------------------------------------------
if [ "$SKIP_PIPER" = 0 ]; then
    step "[2/4] Piper TTS binary"
    if command -v piper >/dev/null 2>&1; then
        echo "Piper already installed: $(command -v piper)"
    else
        asset=""
        case "$OS" in
            Darwin)
                # Homebrew has no piper formula; use the upstream release build.
                case "$ARCH" in
                    arm64|aarch64) asset="piper_macos_aarch64.tar.gz" ;;
                    x86_64)        asset="piper_macos_x64.tar.gz" ;;
                    *) echo "ERROR: unsupported architecture '$ARCH'" >&2; exit 1 ;;
                esac
                ;;
            Linux)
                case "$ARCH" in
                    x86_64|amd64)  asset="piper_linux_x86_64.tar.gz" ;;
                    aarch64|arm64) asset="piper_linux_aarch64.tar.gz" ;;
                    armv7l)        asset="piper_linux_armv7l.tar.gz" ;;
                    *) echo "ERROR: unsupported architecture '$ARCH'" >&2; exit 1 ;;
                esac
                ;;
            *)
                echo "ERROR: unsupported OS '$OS' - use scripts/setup.ps1 on Windows." >&2
                exit 1
                ;;
        esac
        tmp="$(mktemp -d)"
        echo "Downloading $asset ..."
        curl -fL --progress-bar -o "$tmp/piper.tar.gz" \
            "https://github.com/rhasspy/piper/releases/latest/download/$asset"
        sudo rm -rf /opt/piper
        sudo mkdir -p /opt/piper /usr/local/bin
        sudo tar -xzf "$tmp/piper.tar.gz" -C /opt/piper --strip-components=1
        sudo ln -sf /opt/piper/piper /usr/local/bin/piper
        rm -rf "$tmp"
        command -v piper >/dev/null 2>&1 || { echo "ERROR: piper not on PATH after install" >&2; exit 1; }
        echo "Piper OK: $(command -v piper)"
    fi
else
    step "[2/4] Piper binary, SKIPPED"
fi

# ------------------------------------------------------------
# [3/4] Voice models (Kokoro for English, Piper for Hindi + Amy fallback)
# ------------------------------------------------------------
if [ "$SKIP_VOICES" = 0 ]; then
    step "[3/4] Voice model downloads"
    mkdir -p voices

    fetch() {
        local url="$1" out="$2"
        if [ -s "$out" ]; then
            echo "  [skip] $(basename "$out") already present"
        else
            echo "  [get ] $(basename "$out")"
            curl -fL --progress-bar -o "$out" "$url"
        fi
    }

    HF_AMY="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium"
    HF_HI="https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium"
    KOKORO="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

    fetch "$HF_AMY/en_US-amy-medium.onnx"            "voices/en_US-amy-medium.onnx"
    fetch "$HF_AMY/en_US-amy-medium.onnx.json"       "voices/en_US-amy-medium.onnx.json"
    fetch "$HF_HI/hi_IN-priyamvada-medium.onnx"      "voices/hi_IN-priyamvada-medium.onnx"
    fetch "$HF_HI/hi_IN-priyamvada-medium.onnx.json" "voices/hi_IN-priyamvada-medium.onnx.json"
    fetch "$KOKORO/kokoro-v1.0.onnx"                 "voices/kokoro-v1.0.onnx"
    fetch "$KOKORO/voices-v1.0.bin"                  "voices/voices-v1.0.bin"
else
    step "[3/4] Voice models, SKIPPED"
fi

# ------------------------------------------------------------
# [4/4] Ollama model pull + health check
# ------------------------------------------------------------
if [ "$SKIP_OLLAMA" = 0 ]; then
    step "[4/4] Ollama"
    DEFAULT_MODEL="gemma3:4b"
    MODEL="$DEFAULT_MODEL"
    if [ -f config.ini ]; then
        parsed=$(awk -F= '
            /^\[OLLAMA\]/ {in_section=1; next}
            /^\[/         {in_section=0}
            in_section && $1 ~ /^[[:space:]]*model[[:space:]]*$/ {
                gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit
            }' config.ini)
        MODEL="${parsed:-$DEFAULT_MODEL}"
    fi

    # RAG embedding model, defaults to nomic-embed-text, override via [RAG]
    # embed_model in config.ini.
    DEFAULT_EMBED="nomic-embed-text"
    EMBED_MODEL="$DEFAULT_EMBED"
    if [ -f config.ini ]; then
        parsed=$(awk -F= '
            /^\[RAG\]/ {in_section=1; next}
            /^\[/      {in_section=0}
            in_section && $1 ~ /^[[:space:]]*embed_model[[:space:]]*$/ {
                gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit
            }' config.ini)
        EMBED_MODEL="${parsed:-$DEFAULT_EMBED}"
    fi

    if command -v ollama >/dev/null 2>&1; then
        echo "Pulling Ollama chat model: $MODEL"
        ollama pull "$MODEL"
        echo "Pulling Ollama embed model: $EMBED_MODEL"
        ollama pull "$EMBED_MODEL"
    else
        echo "WARNING: ollama CLI not installed, skipping model pulls."
        echo "         Install from https://ollama.com then run:"
        echo "           ollama pull $MODEL"
        echo "           ollama pull $EMBED_MODEL"
    fi

    if curl -s --max-time 3 http://localhost:11434/api/tags > /dev/null 2>&1; then
        echo "Ollama OK on :11434. Available models:"
        curl -s http://localhost:11434/api/tags | python3 -c \
          "import sys, json; [print(' -', m['name']) for m in json.load(sys.stdin).get('models', [])]" 2>/dev/null || true
    else
        echo "WARNING: Ollama not reachable on :11434, start it before launching the server."
    fi
else
    step "[4/4] Ollama, SKIPPED"
fi

cat <<EOF

============================================
  Setup complete.

  Next steps:
    1. Edit config.ini       (Ollama host/port/model, voice paths)
    2. Add knowledge and train the wake word at http://localhost:8000/admin/
    3. Start the server:
         ./scripts/run.sh

  Health check: http://localhost:8000/health
============================================
EOF

step "Admin UI"
if command -v npm >/dev/null 2>&1; then
    (cd admin-ui && npm install --no-audit --no-fund && npm run build)
else
    echo "WARNING: Node.js/npm not found; install Node 18+ and run: cd admin-ui && npm install && npm run build"
fi
[ -f config.ini ] || cp config.ini.example config.ini
echo
echo "Done. Start with ./scripts/run.sh, then open http://localhost:8000/admin/"


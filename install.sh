#!/bin/bash
# ============================================================
# Maya AI Receptionist - Server Installer
# ============================================================
# Run this on the machine where Ollama is already installed.
# Requires Python 3.10+
# ============================================================

set -e

echo "============================================"
echo "  Maya AI Receptionist - Server Setup"
echo "============================================"

# --- Check Python version ---
PYTHON=$(python3 --version 2>&1)
echo "Python: $PYTHON"

# --- Create virtual environment ---
echo ""
echo "[1/3] Creating Python virtual environment..."
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip

# --- Install dependencies ---
echo ""
echo "[2/3] Installing Python dependencies..."
pip install -r requirements.txt

# --- Verify Ollama is running ---
echo ""
echo "[3/3] Checking Ollama connection..."
if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    echo "Ollama is running."
    echo "Available models:"
    curl -s http://localhost:11434/api/tags | python3 -c \
      "import sys, json; [print(' -', m['name']) for m in json.load(sys.stdin).get('models', [])]"
else
    echo "WARNING: Ollama is not running or not reachable on port 11434."
    echo "Make sure to start Ollama before running the server."
fi

echo ""
echo "============================================"
echo "  Server installation complete!"
echo ""
echo "  Next steps:"
echo "  1. Edit config.ini — set OLLAMA host/port/model"
echo "  2. Edit college_context.txt with your college info"
echo "  3. Activate venv: source venv/bin/activate"
echo "  4. Run: python server.py"
echo ""
echo "  Health check: http://localhost:8000/health"
echo "============================================"

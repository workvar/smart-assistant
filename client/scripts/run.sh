#!/bin/bash
# Start the device client.  Extra flags: --list-devices, --led-test, --server URL
set -e
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"
[ -d venv ] || { echo "Run ./scripts/install.sh first."; exit 1; }
exec venv/bin/python -m smart_assistant_client --config config.ini "$@"

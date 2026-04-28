#!/bin/bash
# Start the Maya server.
set -e

cd "$(dirname "$0")"

if [ ! -d venv ]; then
    echo "venv missing. Run ./createVirtualEnv.sh first." >&2
    exit 1
fi

# shellcheck disable=SC1091
source venv/bin/activate
exec python server.py "$@"

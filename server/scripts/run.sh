#!/usr/bin/env bash
# Start the Smart Assistant server.
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

if [ ! -d venv ]; then
    echo "venv missing. Run scripts/setup.sh first." >&2
    exit 1
fi

# shellcheck disable=SC1091
source venv/bin/activate
exec python -m app "$@"

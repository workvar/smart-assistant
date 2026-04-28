#!/bin/bash
# Pull the Ollama model defined in config.ini ([OLLAMA] model = ...).
# Falls back to the default if config.ini is missing.
set -e

cd "$(dirname "$0")"

DEFAULT_MODEL="timHan/llama3.2korean3B4QKM"
CONFIG="config.ini"

if [ -f "$CONFIG" ]; then
    MODEL=$(awk -F= '
        /^\[OLLAMA\]/ {in_section=1; next}
        /^\[/         {in_section=0}
        in_section && $1 ~ /^[[:space:]]*model[[:space:]]*$/ {
            gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit
        }' "$CONFIG")
fi
MODEL="${MODEL:-$DEFAULT_MODEL}"

if ! command -v ollama >/dev/null 2>&1; then
    echo "ollama CLI not found. Install from https://ollama.com first." >&2
    exit 1
fi

echo "Pulling Ollama model: $MODEL"
ollama pull "$MODEL"

echo
echo "Done. Verify with:  ollama list"

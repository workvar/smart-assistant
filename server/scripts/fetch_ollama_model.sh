#!/usr/bin/env bash
# ============================================================
# Smart Assistant, fetch Ollama models (Linux & macOS)
# ============================================================
# Pulls the chat + embedding models named in config.ini so the
# server has everything it needs before first launch. Safe to re-run;
# `ollama pull` is a no-op when the model is already current.
#
# Usage:
#   bash scripts/fetch_ollama_model.sh                # both models from config.ini
#   bash scripts/fetch_ollama_model.sh llama3.1       # override the chat model
#   bash scripts/fetch_ollama_model.sh --skip-embed   # chat model only (no RAG embed)
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

DEFAULT_MODEL="gemma3:4b"
DEFAULT_EMBED="nomic-embed-text"

MODEL_OVERRIDE=""
SKIP_EMBED=0
for arg in "$@"; do
    case "$arg" in
        --skip-embed) SKIP_EMBED=1 ;;
        -h|--help)    sed -n '2,14p' "$0"; exit 0 ;;
        -*)           echo "Unknown flag: $arg" >&2; exit 2 ;;
        *)            MODEL_OVERRIDE="$arg" ;;
    esac
done

# Read a value from config.ini by [SECTION] + key, with a fallback.
ini_get() {
    local section="$1" key="$2" fallback="$3" parsed=""
    if [ -f config.ini ]; then
        parsed=$(awk -F= -v sec="$section" -v key="$key" '
            $0 ~ "^\\[" sec "\\]" {in_section=1; next}
            /^\[/                  {in_section=0}
            in_section && $1 ~ "^[[:space:]]*" key "[[:space:]]*$" {
                gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit
            }' config.ini)
    fi
    printf '%s' "${parsed:-$fallback}"
}

MODEL="${MODEL_OVERRIDE:-$(ini_get OLLAMA model "$DEFAULT_MODEL")}"
EMBED_MODEL="$(ini_get RAG embed_model "$DEFAULT_EMBED")"

echo "============================================"
echo "  Smart Assistant, Ollama model fetch"
echo "  chat model : $MODEL"
[ "$SKIP_EMBED" = 0 ] && echo "  embed model: $EMBED_MODEL"
echo "============================================"

if ! command -v ollama >/dev/null 2>&1; then
    echo "ERROR: ollama CLI not found on PATH. Install from https://ollama.com then re-run." >&2
    exit 1
fi

echo
echo "Pulling chat model: $MODEL"
ollama pull "$MODEL"

if [ "$SKIP_EMBED" = 0 ]; then
    # Embedding model for the RAG vector index over the college context.
    # Small (~274 MB) and only used to score chunk relevance per query.
    echo
    echo "Pulling embed model: $EMBED_MODEL"
    ollama pull "$EMBED_MODEL"
fi

# Health check + list of locally available models.
if curl -s --max-time 3 http://localhost:11434/api/tags > /dev/null 2>&1; then
    echo
    echo "Ollama OK on :11434. Available models:"
    curl -s http://localhost:11434/api/tags | python3 -c \
        "import sys, json; [print(' -', m['name']) for m in json.load(sys.stdin).get('models', [])]" 2>/dev/null || true
else
    echo "WARNING: Ollama not reachable on :11434, start it before launching the server." >&2
fi

echo
echo "Done."

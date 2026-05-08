#!/bin/bash
# Download every TTS asset the server needs:
#   * Kokoro ONNX model + voices pack (English, natural prosody)
#   * Piper Hindi voice                (hi_IN-pratham-medium)
#
# Re-running this is safe — files that already exist are skipped.
set -e

cd "$(dirname "$0")"
mkdir -p voices

KOKORO_BASE="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
# Hindi female voice (priyamvada). Was male pratham — switched so both
# English (Kokoro af_heart) and Hindi share a female voice.
PIPER_HI_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium"

fetch() {
    local url="$1"
    local out="$2"
    if [ -f "$out" ]; then
        echo "  [skip] $out already present"
        return
    fi
    echo "  [get ] $url"
    curl -L --fail --progress-bar -o "$out" "$url"
}

echo "Downloading Kokoro 82M ONNX (~310 MB) ..."
fetch "$KOKORO_BASE/kokoro-v1.0.onnx"  "voices/kokoro-v1.0.onnx"
fetch "$KOKORO_BASE/voices-v1.0.bin"   "voices/voices-v1.0.bin"

echo
echo "Downloading Piper Hindi voice (hi_IN-priyamvada-medium, female) ..."
fetch "$PIPER_HI_BASE/hi_IN-priyamvada-medium.onnx"      "voices/hi_IN-priyamvada-medium.onnx"
fetch "$PIPER_HI_BASE/hi_IN-priyamvada-medium.onnx.json" "voices/hi_IN-priyamvada-medium.onnx.json"

echo
echo "Done. Files in voices/:"
ls -lh voices/

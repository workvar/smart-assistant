#!/bin/bash
# ============================================================
# Maya AI Receptionist — Unified Raspberry Pi Setup
# ============================================================
# One-shot setup for a fresh Raspberry Pi. Runs, in order:
#
#   1. install.sh           — system deps, venv, Python packages,
#                             openWakeWord + Whisper models
#   2. setup_leds.sh        — enables SPI, installs mpg123 and
#                             the Adafruit NeoPixel libs
#   3. prerender_voices.sh  — pre-renders fixed phrases so first
#                             boot doesn't pay the Piper cost
#   4. (optional) systemd   — installs maya-client.service so the
#                             client auto-starts on boot
#
# Usage:
#   chmod +x script/setup-pi.sh
#   ./scripts/setup-pi.sh                 # interactive
#   ./scripts/setup-pi.sh --yes           # accept all defaults
#   ./scripts/setup-pi.sh --skip-leds     # headless build, no LEDs
#   ./scripts/setup-pi.sh --skip-autostart
#
# Run from the repo root, or from anywhere — paths are derived
# from the script's own location.
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

ASSUME_YES=0
SKIP_LEDS=0
SKIP_AUTOSTART=0
SKIP_VOICES=0

for arg in "$@"; do
    case "$arg" in
        --yes|-y)         ASSUME_YES=1 ;;
        --skip-leds)      SKIP_LEDS=1 ;;
        --skip-autostart) SKIP_AUTOSTART=1 ;;
        --skip-voices)    SKIP_VOICES=1 ;;
        -h|--help)
            sed -n '2,25p' "$0"
            exit 0 ;;
        *)
            echo "Unknown option: $arg"
            echo "Run with --help for usage."
            exit 1 ;;
    esac
done

confirm() {
    # $1 = prompt, $2 = default (Y or N)
    local prompt="$1" default="${2:-Y}" reply
    if [ "$ASSUME_YES" -eq 1 ]; then
        return 0
    fi
    if [ "$default" = "Y" ]; then
        read -r -p "$prompt [Y/n] " reply
        [[ -z "$reply" || "$reply" =~ ^[Yy] ]]
    else
        read -r -p "$prompt [y/N] " reply
        [[ "$reply" =~ ^[Yy] ]]
    fi
}

banner() {
    echo
    echo "============================================================"
    echo "  $1"
    echo "============================================================"
}

# --- Pi sanity check (warn, don't block — script also works on dev boxes) ---
if [ -f /proc/device-tree/model ]; then
    MODEL="$(tr -d '\0' < /proc/device-tree/model)"
    echo "Hardware: $MODEL"
else
    echo "Hardware: not a Raspberry Pi (continuing anyway)."
fi

banner "[1/4] Base install (system deps, venv, models)"
bash "$SCRIPT_DIR/install.sh"

if [ "$SKIP_LEDS" -eq 0 ]; then
    banner "[2/4] RGB LED setup (SPI, mpg123, NeoPixel libs)"
    if confirm "Install LED stack now?" Y; then
        bash "$SCRIPT_DIR/setup_leds.sh"
    else
        echo "Skipped. Re-run later with: ./scripts/setup_leds.sh"
    fi
else
    echo "[2/4] LED setup skipped (--skip-leds)."
fi

if [ "$SKIP_VOICES" -eq 0 ]; then
    banner "[3/4] Pre-rendering fixed phrases"
    if confirm "Pre-render voice cache now? (faster first boot)" Y; then
        bash "$SCRIPT_DIR/prerender_voices.sh"
    else
        echo "Skipped. Re-run later with: ./scripts/prerender_voices.sh"
    fi
else
    echo "[3/4] Voice pre-render skipped (--skip-voices)."
fi

# --- systemd auto-start ---
banner "[4/4] Auto-start on boot (systemd)"
SERVICE_SRC="$PROJECT_DIR/maya-client.service"
SERVICE_DST="/etc/systemd/system/maya-client.service"

if [ "$SKIP_AUTOSTART" -eq 1 ]; then
    echo "Auto-start skipped (--skip-autostart)."
elif [ ! -f "$SERVICE_SRC" ]; then
    echo "maya-client.service not found at $SERVICE_SRC — skipping."
elif ! command -v systemctl >/dev/null 2>&1; then
    echo "systemctl not available on this system — skipping."
elif confirm "Install maya-client.service so Maya starts on boot?" Y; then
    RUN_USER="${SUDO_USER:-$USER}"
    TMP_SERVICE="$(mktemp)"
    # Substitute User= and the two paths so the unit works no matter
    # where the repo was cloned.
    sed \
        -e "s|^User=.*|User=$RUN_USER|" \
        -e "s|^WorkingDirectory=.*|WorkingDirectory=$PROJECT_DIR|" \
        -e "s|^ExecStart=.*|ExecStart=$PROJECT_DIR/venv/bin/python client.py --config config.ini|" \
        "$SERVICE_SRC" > "$TMP_SERVICE"

    echo "Installing service as user '$RUN_USER' at $SERVICE_DST"
    sudo cp "$TMP_SERVICE" "$SERVICE_DST"
    rm -f "$TMP_SERVICE"
    sudo systemctl daemon-reload
    sudo systemctl enable maya-client
    echo "Service enabled. Start it now with:  sudo systemctl start maya-client"
else
    echo "Auto-start skipped. You can run Maya manually with ./run.sh"
fi

banner "Setup complete"
cat <<EOF
Next steps:
  1. Edit  $PROJECT_DIR/config.ini  — set SERVER host and port,
     mic device index, and LED settings.
  2. List audio devices:  ./run.sh --list-devices
  3. Launch Maya:         ./run.sh
  4. Optional LED smoke test: ./scripts/RGBtest.sh

Logs (if started via systemd):
  journalctl -u maya-client -f
EOF

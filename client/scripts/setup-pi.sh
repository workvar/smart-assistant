#!/bin/bash
# One-shot Raspberry Pi setup: install, LEDs, and start on boot.
#   ./scripts/setup-pi.sh [--yes] [--skip-leds] [--skip-autostart]
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
YES=0; SKIP_LEDS=0; SKIP_AUTOSTART=0
for arg in "$@"; do
    case "$arg" in
        --yes|-y) YES=1 ;;
        --skip-leds) SKIP_LEDS=1 ;;
        --skip-autostart) SKIP_AUTOSTART=1 ;;
        *) echo "unknown option $arg"; exit 1 ;;
    esac
done
confirm() { [ "$YES" -eq 1 ] && return 0; read -r -p "$1 [Y/n] " r; [[ -z "$r" || "$r" =~ ^[Yy] ]]; }

bash "$SCRIPT_DIR/install.sh"
if [ "$SKIP_LEDS" -eq 0 ] && confirm "Set up the LED strip (SPI)?"; then
    bash "$SCRIPT_DIR/setup_leds.sh"
fi
if [ "$SKIP_AUTOSTART" -eq 0 ] && command -v systemctl >/dev/null && confirm "Start the assistant on boot?"; then
    RUN_USER="${SUDO_USER:-$USER}"
    sed -e "s|^User=.*|User=$RUN_USER|" \
        -e "s|^WorkingDirectory=.*|WorkingDirectory=$PROJECT_DIR|" \
        -e "s|^ExecStart=.*|ExecStart=$PROJECT_DIR/venv/bin/python -m smart_assistant_client --config config.ini|" \
        "$PROJECT_DIR/smart-assistant-client.service" | sudo tee /etc/systemd/system/smart-assistant-client.service >/dev/null
    sudo systemctl daemon-reload
    sudo systemctl enable --now smart-assistant-client
    echo "Running. Logs: journalctl -u smart-assistant-client -f"
fi
echo "Edit $PROJECT_DIR/config.ini to point [SERVER] host at your server."

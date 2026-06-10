#!/usr/bin/env bash
# One-shot setup for The Mill Phone on a fresh Raspberry Pi OS (Bookworm/Lite).
#
# Usage:
#   bash install.sh           — install everything, use current user
#   bash install.sh phone     — install everything, service runs as 'phone'
#
# Run from the pi/ directory (git clone first):
#   git clone <repo> ~/millphone && cd ~/millphone/pi && bash install.sh
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_USER="${1:-$(whoami)}"
USER_UID=$(id -u "$SERVICE_USER" 2>/dev/null || echo "1000")

echo "================================================"
echo "  The Mill Phone — Pi Setup"
echo "  User:  $SERVICE_USER (uid $USER_UID)"
echo "  Path:  $SCRIPT_DIR"
echo "================================================"
echo

# ── System packages ──────────────────────────────────────────────────────────
echo "== System packages =="
sudo apt-get update -qq
sudo apt-get install -y \
  python3-pygame \
  python3-gpiozero \
  python3-flask \
  python3-numpy \
  python3-pip

# ── Pip packages (Adafruit NeoPixel SPI — not available via apt) ─────────────
echo
echo "== Pip packages =="
sudo pip3 install --break-system-packages \
  adafruit-blinka \
  adafruit-circuitpython-neopixel-spi

# ── Hardware interfaces ───────────────────────────────────────────────────────
echo
echo "== Hardware interfaces =="
sudo raspi-config nonint do_spi 0    # SPI — required for status LED (WS2812 on BCM10)
sudo raspi-config nonint do_audio 1  # Force audio to 3.5mm jack (1=headphones, 2=HDMI)

# ── Group membership ─────────────────────────────────────────────────────────
echo
echo "== Group membership =="
sudo usermod -aG audio,gpio,spi "$SERVICE_USER" 2>/dev/null || true

# ── Sudoers (WiFi management + shutdown) ─────────────────────────────────────
echo
echo "== Sudoers =="
sudo cp "$SCRIPT_DIR/sudoers-millphone" /etc/sudoers.d/millphone
# Replace hardcoded 'phone' username with the actual service user
sudo sed -i "s/^phone /$SERVICE_USER /g" /etc/sudoers.d/millphone
sudo chmod 440 /etc/sudoers.d/millphone

# ── Audio directory ───────────────────────────────────────────────────────────
mkdir -p "$SCRIPT_DIR/audio"

# ── PipeWire linger ───────────────────────────────────────────────────────────
# Makes PipeWire start for this user on boot without a desktop session.
# Without this, the service starts before PipeWire and audio fails.
echo
echo "== PipeWire linger =="
sudo loginctl enable-linger "$SERVICE_USER"

# ── Systemd service ───────────────────────────────────────────────────────────
echo
echo "== Systemd service =="
sudo cp "$SCRIPT_DIR/millphone.service" /etc/systemd/system/millphone.service
sudo sed -i "s|__USER__|$SERVICE_USER|g"   /etc/systemd/system/millphone.service
sudo sed -i "s|__WORKDIR__|$SCRIPT_DIR|g"  /etc/systemd/system/millphone.service
sudo sed -i "s|__UID__|$USER_UID|g"        /etc/systemd/system/millphone.service
sudo systemctl daemon-reload
sudo systemctl enable millphone.service

# ── Tailscale ─────────────────────────────────────────────────────────────────
echo
echo "== Tailscale =="
if command -v tailscale &>/dev/null; then
  echo "   Already installed — skipping."
else
  echo "   Installing Tailscale..."
  curl -fsSL https://tailscale.com/install.sh | sh
  echo "   Installed. Auth after reboot with: sudo tailscale up"
fi

# ── Done ──────────────────────────────────────────────────────────────────────
echo
echo "================================================"
echo "  Setup complete."
echo "================================================"
echo
echo "Manual steps remaining:"
echo "  1. Copy audio files to:  $SCRIPT_DIR/audio/"
echo "  2. Copy config.json if you have a backup"
echo "  3. Reboot:               sudo reboot"
echo "  4. Auth Tailscale:       sudo tailscale up"
echo "     (opens a login URL — paste into browser)"
echo
echo "After reboot:"
echo "  Status:   sudo systemctl status millphone"
echo "  Logs:     journalctl -u millphone -f"
echo "  Web UI:   http://themillphone.local/"

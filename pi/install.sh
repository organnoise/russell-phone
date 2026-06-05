#!/usr/bin/env bash
# One-shot setup for The Mill Phone on Raspberry Pi OS.
# Run from the pi/ folder:   bash install.sh
set -e

echo "== Installing system packages =="
sudo apt-get update
# Prebuilt-for-Pi packages — avoids slow pip compiles. gpiozero ships with Pi OS.
sudo apt-get install -y python3-pygame python3-gpiozero python3-flask python3-numpy

echo
echo "== Forcing audio out to the 3.5mm jack =="
# 1 = headphone jack, 2 = HDMI. Harmless if already set.
sudo raspi-config nonint do_audio 1 || true

echo
echo "== Done. =="
echo "Put your .wav files in:  $(pwd)/audio/"
echo "Test now with:           python3 main.py"
echo "Install auto-start with: bash install.sh service"

# Optional: install + enable the systemd service
if [ "$1" = "service" ]; then
  echo
  echo "== Installing systemd service =="
  SERVICE_SRC="$(pwd)/millphone.service"
  # Patch WorkingDirectory/ExecStart/User to this checkout + current user
  sudo cp "$SERVICE_SRC" /etc/systemd/system/millphone.service
  sudo sed -i "s|__WORKDIR__|$(pwd)|g" /etc/systemd/system/millphone.service
  sudo sed -i "s|__USER__|$(whoami)|g" /etc/systemd/system/millphone.service
  sudo systemctl daemon-reload
  sudo systemctl enable millphone.service
  sudo systemctl restart millphone.service
  echo "Service installed. Check it with:  sudo systemctl status millphone"
  echo "Live logs:                          journalctl -u millphone -f"
fi

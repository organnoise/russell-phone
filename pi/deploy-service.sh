#!/usr/bin/env bash
# Install/update the systemd service from the repo template.
# Run from the pi/ directory after rsyncing: bash deploy-service.sh
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_USER="$(whoami)"
USER_UID=$(id -u "$SERVICE_USER")

sudo cp "$SCRIPT_DIR/millphone.service" /etc/systemd/system/millphone.service
sudo sed -i "s|__USER__|$SERVICE_USER|g"  /etc/systemd/system/millphone.service
sudo sed -i "s|__WORKDIR__|$SCRIPT_DIR|g" /etc/systemd/system/millphone.service
sudo sed -i "s|__UID__|$USER_UID|g"       /etc/systemd/system/millphone.service
sudo systemctl daemon-reload
sudo systemctl restart millphone
echo "Service updated and restarted."

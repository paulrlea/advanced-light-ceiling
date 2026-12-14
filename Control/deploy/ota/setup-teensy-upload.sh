#!/bin/bash
# One-time, ON THE POTATO, with sudo:   sudo bash ~/LightCeiling/Control/deploy/ota/setup-teensy-upload.sh
# Installs teensy_loader_cli and lets roof (dialout group) reach the Teensy's bootloader, so
# update-teensy.ps1 can flash firmware over Wi-Fi without unplugging anything.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }
apt-get update -o Acquire::PDiffs=false
apt-get install -y --no-install-recommends teensy-loader-cli
cat > /etc/udev/rules.d/00-teensy.rules <<'RULES'
# Teensy: serial and the HalfKay bootloader (16c0:0478), for roof via the dialout group.
ATTRS{idVendor}=="16c0", ATTRS{idProduct}=="04[789B]?", ENV{ID_MM_DEVICE_IGNORE}="1", ENV{ID_MM_PORT_IGNORE}="1"
SUBSYSTEMS=="usb", ATTRS{idVendor}=="16c0", ATTRS{idProduct}=="04[789a]?", GROUP="dialout", MODE="0660"
KERNEL=="hidraw*", ATTRS{idVendor}=="16c0", ATTRS{idProduct}=="04[789a]?", GROUP="dialout", MODE="0660"
RULES
udevadm control --reload-rules
udevadm trigger
echo "teensy_loader_cli $(command -v teensy_loader_cli) installed; bootloader access for dialout set up"

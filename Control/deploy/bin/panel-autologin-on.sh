#!/bin/sh
# Log roof in automatically on the Potato's screen at boot, which starts the panel.
# Anyone at the Potato's keyboard then gets a shell as roof, who has passwordless sudo.

. "$(dirname "$(readlink -f "$0")")/panel-common.sh"

if [ -f "$AUTOLOGIN" ]; then
    echo "Auto-login is already on."
    exit 0
fi

echo "This logs roof in on the screen at boot, with no password, and starts the panel."
echo "Anyone with a keyboard on the Potato gets a shell that has sudo."
printf "Turn auto-login on? [y/N] "
read -r answer
[ "$answer" = "y" ] || [ "$answer" = "Y" ] || { echo "Left off."; exit 0; }

sudo install -D -m 644 "$REPO/Control/deploy/autologin.conf" "$AUTOLOGIN" &&
sudo systemctl daemon-reload &&
echo "Auto-login is on. Reboot to start the panel that way: sudo reboot"

#!/bin/sh
# Stop logging in automatically at boot. The screen shows a normal login prompt again, and the
# panel no longer starts by itself (start it with ~/panel-start.sh after logging in).

. "$(dirname "$(readlink -f "$0")")/panel-common.sh"

if [ ! -f "$AUTOLOGIN" ]; then
    echo "Auto-login is already off."
    exit 0
fi

sudo rm -f "$AUTOLOGIN" &&
sudo rmdir --ignore-fail-on-non-empty "$(dirname "$AUTOLOGIN")" &&
sudo systemctl daemon-reload &&
echo "Auto-login is off. It takes effect at the next boot."

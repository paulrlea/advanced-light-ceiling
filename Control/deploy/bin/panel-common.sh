#!/bin/sh
# Shared by the panel-*.sh scripts. Not meant to be run on its own.

REPO="$HOME/LightCeiling"
PYTHON="$HOME/panelvenv/bin/python"
CONFIG="$HOME/.config/lightceiling/panel.env"
LOG_DIR="$HOME/.local/state/lightceiling"
AUTOLOGIN="/etc/systemd/system/getty@tty1.service.d/autologin.conf"
mkdir -p "$LOG_DIR" "$(dirname "$CONFIG")"

# Print the pid and succeed only if there is one. (A bare `pgrep | head -1` always succeeds,
# because the pipeline's status is head's.) The bracket keeps pgrep from matching itself.
panel_pid() { pgrep -f "[C]ontrol/panel/main.py" | head -1 | grep .; }
kiosk_pid() { pgrep -f "[d]eploy/panel-kiosk.sh" | head -1 | grep .; }

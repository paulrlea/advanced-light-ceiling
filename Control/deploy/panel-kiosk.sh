#!/bin/sh
# Run the control panel on the console, restarting it if it crashes.
#
# Started from ~/.bash_profile on tty1 after auto-login (see README.md in this folder).
#   - Quit on purpose (Esc, Ctrl+C, Ctrl+Q)  -> exit code 0 -> you get a shell on the screen.
#   - Crash, or killed by the watchdog       -> anything else -> restart after a short pause.
#
# Override the panel's options without editing this file:
#   echo 'PANEL_ARGS="--link sim --host 192.168.1.164"' > ~/.config/lightceiling/panel.env

REPO="$HOME/LightCeiling"
PYTHON="$HOME/panelvenv/bin/python"
PANEL_ARGS="--link teensy"
CONFIG="$HOME/.config/lightceiling/panel.env"
LOG_DIR="$HOME/.local/state/lightceiling"

[ -f "$CONFIG" ] && . "$CONFIG"
mkdir -p "$LOG_DIR"

export QT_QPA_PLATFORM=linuxfb
cd "$REPO" || exit 1

while :; do
    # shellcheck disable=SC2086  # PANEL_ARGS is a list of options on purpose
    "$PYTHON" Control/panel/main.py $PANEL_ARGS --fullscreen \
        --log "$LOG_DIR/panel.log" --heartbeat "$LOG_DIR/panel.beat"
    code=$?
    if [ "$code" -eq 0 ]; then
        clear
        echo "Panel closed. Start it again with:  $0"
        exit 0
    fi
    echo "Panel exited with code $code; restarting in 3 s (Ctrl+C here to stop)."
    sleep 3 || exit 1
done

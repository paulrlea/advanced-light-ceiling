#!/bin/sh
# Start the control panel on the Potato's screen, restarting it if it crashes.
# Quit with Esc or Ctrl+C. Add --once to run it a single time, with no restart loop (for debugging).

. "$(dirname "$(readlink -f "$0")")/panel-common.sh"

if panel_pid >/dev/null; then
    echo "The panel is already running (pid $(panel_pid)). Stop it first: ~/panel-stop.sh"
    exit 1
fi

if [ "$1" = "--once" ]; then
    [ -f "$CONFIG" ] && . "$CONFIG"
    cd "$REPO" || exit 1
    echo "Starting the panel once ($PANEL_ARGS). Esc or Ctrl+C to quit."
    # shellcheck disable=SC2086
    QT_QPA_PLATFORM=linuxfb exec "$PYTHON" Control/panel/main.py ${PANEL_ARGS:---link teensy} \
        --fullscreen --log "$LOG_DIR/panel.log" --heartbeat "$LOG_DIR/panel.beat"
fi

exec "$REPO/Control/deploy/panel-kiosk.sh"

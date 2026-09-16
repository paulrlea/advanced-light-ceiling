#!/bin/sh
# Is the panel running, what is it connected to, and is it healthy?

. "$(dirname "$(readlink -f "$0")")/panel-common.sh"

pid=$(panel_pid)
if [ -n "$pid" ]; then
    echo "Panel:       running (pid $pid, up $(ps -o etime= -p "$pid" | tr -d ' '))"
else
    echo "Panel:       not running"
fi
[ -n "$(kiosk_pid)" ] && echo "Started by:  kiosk (restarts after a crash)"

args="--link teensy (default)"
[ -f "$CONFIG" ] && . "$CONFIG" && [ -n "$PANEL_ARGS" ] && args="$PANEL_ARGS"
echo "Link:        $args      (change with ~/panel-link.sh)"

if [ -f "$LOG_DIR/panel.beat" ]; then
    age=$(( $(date +%s) - $(stat -c %Y "$LOG_DIR/panel.beat") ))
    if [ -n "$pid" ] && [ "$age" -gt 15 ]; then
        echo "Heartbeat:   ${age}s old: STUCK (the watchdog will restart it)"
    elif [ -n "$pid" ]; then
        echo "Heartbeat:   ${age}s old: healthy"
    fi
fi

[ -f "$AUTOLOGIN" ] && echo "Auto-login:  on (the panel starts at boot)" \
                    || echo "Auto-login:  off (turn on with ~/panel-autologin-on.sh)"
echo "Watchdog:    $(systemctl is-active panel-watchdog.timer 2>/dev/null)"

if [ -f "$LOG_DIR/panel.log" ]; then
    echo
    echo "Last log lines ($LOG_DIR/panel.log):"
    tail -5 "$LOG_DIR/panel.log" | sed 's/^/  /'
fi

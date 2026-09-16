#!/bin/sh
# Restart the panel if its heartbeat goes stale.
#
# A panel that exits is restarted by whatever launched it (panel-kiosk.sh's loop, or the systemd
# unit's Restart=always). Neither can see a panel that is still running but stuck: with linuxfb
# the last frame stays on screen, so a wedged panel looks like a live one. main.py --heartbeat
# touches a file from a Qt timer, which only fires while the event loop runs, so a stale file means
# the loop has stopped.
#
# Works for both ways of running the panel:
#   kiosk (auto-login, panel-kiosk.sh)   heartbeat in ~roof/.local/state/lightceiling/
#   systemd unit                         heartbeat in /run/lightceiling/
# Run by panel-watchdog.timer every 30 s.

MAX_AGE=${MAX_AGE:-15}                      # seconds; the panel writes every second
UNIT=lightceiling-panel.service

for BEAT in /run/lightceiling/panel.beat /home/roof/.local/state/lightceiling/panel.beat; do
    [ -f "$BEAT" ] || continue
    age=$(( $(date +%s) - $(stat -c %Y "$BEAT") ))
    [ "$age" -le "$MAX_AGE" ] && continue
    # A heartbeat that stopped because the panel was closed on purpose is not a hang.
    pgrep -f "[C]ontrol/panel/main.py" >/dev/null || continue

    logger -t panel-watchdog "heartbeat ${age}s old (limit ${MAX_AGE}s) at $BEAT: restarting the panel"
    if systemctl is-active --quiet "$UNIT"; then
        systemctl restart "$UNIT"
    else
        # Kiosk mode: kill it hard. A stuck event loop can't act on SIGTERM anyway, and a non-zero
        # exit is what tells panel-kiosk.sh to start it again rather than drop to a shell.
        pkill -KILL -f "[C]ontrol/panel/main.py"
    fi
done

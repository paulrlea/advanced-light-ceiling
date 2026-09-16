#!/bin/sh
# Restart the panel if its heartbeat goes stale.
#
# systemd's Restart=always covers a panel that exits. It cannot see a panel that is still running
# but stuck: with linuxfb the last frame stays on the screen, so a wedged panel looks like a live
# one. main.py --heartbeat touches a file from a Qt timer, which only fires while the event loop
# runs, so a stale file means the loop has stopped.
#
# Install alongside panel-watchdog.timer (every 30 s), or run from cron.

BEAT=${1:-/run/lightceiling/panel.beat}
MAX_AGE=${2:-15}          # seconds; the panel writes every second
UNIT=${3:-lightceiling-panel.service}

[ -f "$BEAT" ] || exit 0  # not started yet, or heartbeats are off: nothing to judge

now=$(date +%s)
age=$((now - $(stat -c %Y "$BEAT")))
[ "$age" -le "$MAX_AGE" ] && exit 0

logger -t panel-watchdog "heartbeat ${age}s old (limit ${MAX_AGE}s) — restarting $UNIT"
systemctl restart "$UNIT"

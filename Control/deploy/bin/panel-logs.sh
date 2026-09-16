#!/bin/sh
# Follow the panel's log: starts, links, controller, crashes. Ctrl+C to stop following.
# Watchdog restarts are listed first.

. "$(dirname "$(readlink -f "$0")")/panel-common.sh"

echo "Watchdog restarts today:"
journalctl -t panel-watchdog --since today --no-pager -o short 2>/dev/null | sed 's/^/  /' | tail -5
[ -z "$(journalctl -t panel-watchdog --since today -q 2>/dev/null)" ] && echo "  none"
echo
echo "Panel log ($LOG_DIR/panel.log):"
touch "$LOG_DIR/panel.log"
exec tail -n 30 -f "$LOG_DIR/panel.log"

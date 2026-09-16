#!/bin/sh
# Restart the control panel, for example after updating the code.
#   From the kiosk (auto-login): it comes straight back on the screen.
#   Otherwise: stops it; start it again with ~/panel-start.sh.

. "$(dirname "$(readlink -f "$0")")/panel-common.sh"

pid=$(panel_pid)
if [ -n "$(kiosk_pid)" ] && [ -n "$pid" ]; then
    kill -KILL "$pid"                       # a non-zero exit, so the kiosk loop starts it again
    echo "Panel restarting (back in about 3 s)."
elif [ -n "$pid" ]; then
    "$(dirname "$(readlink -f "$0")")/panel-stop.sh"
    echo "It wasn't started by the kiosk, so start it again with: ~/panel-start.sh"
else
    echo "The panel isn't running. Start it with: ~/panel-start.sh"
fi

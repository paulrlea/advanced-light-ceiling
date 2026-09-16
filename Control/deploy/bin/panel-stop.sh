#!/bin/sh
# Stop the control panel cleanly (the same as pressing Esc). It will not restart on its own.

. "$(dirname "$(readlink -f "$0")")/panel-common.sh"

pid=$(panel_pid)
if [ -z "$pid" ]; then
    echo "The panel isn't running."
    exit 0
fi

kill -INT "$pid"                            # a clean quit: exit code 0, so the kiosk won't restart it
for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 0.5
    panel_pid >/dev/null || { echo "Panel stopped."; exit 0; }
done

echo "It didn't stop within 5 s (stuck?). Forcing it."
kiosk=$(kiosk_pid)
[ -n "$kiosk" ] && kill "$kiosk"            # otherwise the kiosk would restart a killed panel
kill -KILL "$pid"
echo "Panel stopped."

#!/bin/sh
# Choose what the panel controls. Takes effect the next time it starts (~/panel-restart.sh).
#   ~/panel-link.sh teensy            the ceiling's Teensy over USB (the default)
#   ~/panel-link.sh sim [host]        the simulator on the PC (default host 192.168.1.164)
#   ~/panel-link.sh none              a dry run: nothing is sent

. "$(dirname "$(readlink -f "$0")")/panel-common.sh"

case "$1" in
    teensy) args="--link teensy" ;;
    sim)    args="--link sim --host ${2:-192.168.1.164}" ;;
    none)   args="--link none" ;;
    *)
        echo "Usage: $0 teensy | sim [host] | none"
        [ -f "$CONFIG" ] && echo "Currently: $(cat "$CONFIG")" || echo "Currently: --link teensy (default)"
        exit 1 ;;
esac

echo "PANEL_ARGS=\"$args\"" > "$CONFIG"
echo "Link set to: $args"
if panel_pid >/dev/null; then
    echo "The panel is running with the old link. Apply it with: ~/panel-restart.sh"
fi

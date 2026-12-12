#!/bin/bash
# Runs ON THE POTATO as roof (update-potato.ps1 copies it over and starts it).
#
#   apply-update.sh BUNDLE.tar.gz VERSION     install a new Control/ tree, restart, roll back on failure
#   apply-update.sh --rollback                put the previous version back
#
# No sudo needed: the app folder belongs to roof, and the panel service has Restart=always, so
# ending the panel process makes systemd start the new code within a few seconds.
set -euo pipefail

APP=${LC_APP:-/home/roof/LightCeiling}
PY=${LC_PY:-/home/roof/panelvenv/bin/python}
BEAT=${LC_BEAT:-/run/lightceiling/panel.beat}
PATTERN=${LC_PATTERN:-Control/panel/main.py}
WAIT_S=${LC_WAIT_S:-40}        # time allowed for the new panel to come up
STEADY_S=${LC_STEADY_S:-10}    # and then stay up
NEW="$APP.new"
PREV="$APP.prev"

say() { echo "[update] $*"; }

panel_pid() { pgrep -u "$(id -u)" -f "$PATTERN" | head -n1 || true; }

restart_panel() {
    local old
    old=$(panel_pid)
    if [ -n "$old" ]; then
        kill "$old" 2>/dev/null || true
        for _ in $(seq 1 50); do kill -0 "$old" 2>/dev/null || break; sleep 0.1; done
    fi
    if [ -n "${LC_START:-}" ]; then eval "$LC_START"; fi   # tests: no systemd to restart it
}

# The panel counts as up once a new process has been running STEADY_S seconds and its
# heartbeat file was touched after the restart.
wait_healthy() {
    local since=$1 deadline=$((SECONDS + WAIT_S)) pid="" up_at=0
    while [ $SECONDS -lt $deadline ]; do
        local now_pid
        now_pid=$(panel_pid)
        if [ -n "$now_pid" ] && [ "$now_pid" != "$pid" ]; then pid=$now_pid; up_at=$SECONDS; fi
        if [ -z "$now_pid" ]; then pid=""; fi
        if [ -n "$pid" ] && [ $((SECONDS - up_at)) -ge "$STEADY_S" ] && [ -f "$BEAT" ] \
                && [ "$(stat -c %Y "$BEAT" 2>/dev/null || echo 0)" -ge "$since" ]; then
            return 0
        fi
        sleep 1
    done
    return 1
}

swap_in() {   # $1 = folder to make live; the live one becomes .prev
    rm -rf "$PREV"
    mv "$APP" "$PREV"
    mv "$1" "$APP"
}

if [ "${1:-}" = "--rollback" ]; then
    [ -d "$PREV" ] || { say "no previous version to roll back to"; exit 1; }
    say "rolling back to $(cat "$PREV/VERSION" 2>/dev/null || echo 'the previous version')"
    tmp="$APP.swap"
    rm -rf "$tmp"
    mv "$PREV" "$tmp"
    swap_in "$tmp"
    since=$(date +%s)
    restart_panel
    wait_healthy "$since" && { say "rolled back; panel is up"; exit 0; }
    say "rolled back, but the panel did not come up: check /run/lightceiling/panel.log"
    exit 1
fi

BUNDLE=${1:?usage: apply-update.sh BUNDLE.tar.gz VERSION}
VERSION=${2:-unknown}

say "unpacking $VERSION"
rm -rf "$NEW"
mkdir -p "$NEW"
tar -xzf "$BUNDLE" -C "$NEW"
[ -f "$NEW/Control/panel/main.py" ] || { say "bundle has no Control/panel/main.py"; rm -rf "$NEW"; exit 1; }
# Things the Potato owns and an update must not replace: saved presets.
if [ -d "$APP/Control/presets" ]; then
    rm -rf "$NEW/Control/presets"
    cp -a "$APP/Control/presets" "$NEW/Control/presets"
fi
mkdir -p "$NEW/Control/presets"
echo "$VERSION" > "$NEW/VERSION"

say "checking the new code before it goes live"
if ! (cd "$NEW" && "$PY" -m compileall -q Control/panel Control/dmx >/dev/null \
      && QT_QPA_PLATFORM=offscreen timeout 60 "$PY" Control/panel/main.py --link none --no-midi \
         --duration 2 >/tmp/lc-update-smoke.log 2>&1); then
    say "the new code failed its start-up check; nothing changed. Log:"
    tail -n 20 /tmp/lc-update-smoke.log || true
    rm -rf "$NEW"
    exit 1
fi

say "switching over and restarting the panel"
swap_in "$NEW"
since=$(date +%s)
restart_panel
if wait_healthy "$since"; then
    say "done: running $VERSION (previous version kept for --rollback)"
    exit 0
fi

say "the new panel did not stay up; putting the previous version back"
tail -n 20 /run/lightceiling/panel.log 2>/dev/null || true
tmp="$APP.failed"
rm -rf "$tmp"
mv "$APP" "$tmp"
mv "$PREV" "$APP"
since=$(date +%s)
restart_panel
wait_healthy "$since" && say "previous version restored and running" || say "previous version restored, but the panel is not up either"
exit 1

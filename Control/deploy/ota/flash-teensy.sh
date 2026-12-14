#!/bin/bash
# Runs ON THE POTATO as roof (update-teensy.ps1 copies it over with the firmware and starts it).
#
#   flash-teensy.sh FIRMWARE.hex
#
# Puts the Teensy into its bootloader through its USB serial port (the 134-baud request the
# Teensy core listens for), writes the firmware with teensy_loader_cli, and waits for the Teensy
# to come back. The panel loses the Teensy for a few seconds and reconnects by itself; the ceiling
# is dark meanwhile. One-time setup: setup-teensy-upload.sh (needs sudo).
set -euo pipefail
HEX=${1:?usage: flash-teensy.sh FIRMWARE.hex}
PY=${LC_PY:-/home/roof/panelvenv/bin/python}
say() { echo "[teensy] $*"; }

command -v teensy_loader_cli >/dev/null || {
    say "teensy_loader_cli is not installed: run Control/deploy/ota/setup-teensy-upload.sh once (sudo)"
    exit 1
}
[ -s "$HEX" ] || { say "no firmware file $HEX"; exit 1; }

port=""
for p in /dev/serial/by-id/usb-Teensyduino_*-if00 /dev/ttyACM*; do
    [ -e "$p" ] && { port=$p; break; }
done

if [ -n "$port" ]; then
    say "asking the Teensy on $port to enter its bootloader"
    "$PY" - "$port" <<'PYEOF' || true
import sys, serial
try:
    s = serial.Serial(sys.argv[1], 134)   # the Teensy core reboots into HalfKay at 134 baud
    s.close()
except Exception as exc:
    print(f"[teensy] could not open {sys.argv[1]}: {exc}")
PYEOF
else
    say "no Teensy serial port: if the Teensy is plugged in, press its button to enter the bootloader"
fi

say "writing $(basename "$HEX")"
# -w waits for the bootloader (up to the timeout below); -v prints progress.
# A write can fail ("error writing to Teensy"; seen on the first flash after setup). The Teensy
# then stays in its bootloader with the ceiling dark, so try again rather than leave it there.
written=""
for attempt in 1 2 3; do
    if timeout 60 teensy_loader_cli --mcu=TEENSY41 -w -v "$HEX"; then written=1; break; fi
    say "write attempt $attempt failed; retrying in 2 s"
    sleep 2
done
if [ -z "$written" ]; then
    say "could not write the firmware: the Teensy is waiting in its bootloader (ceiling dark). Run update-teensy.ps1 again."
    exit 1
fi

say "waiting for the Teensy to come back"
for _ in $(seq 1 30); do
    if ls /dev/serial/by-id/usb-Teensyduino_*-if00 >/dev/null 2>&1 || ls /dev/ttyACM* >/dev/null 2>&1; then
        say "done: the Teensy is back; the panel reconnects within a few seconds"
        exit 0
    fi
    sleep 1
done
say "the firmware was written, but the Teensy's serial port has not come back"
exit 1

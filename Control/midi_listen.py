"""Log every MIDI message from the MPK mini for N seconds, then summarize per control."""
import sys
import time
from collections import defaultdict

import mido

DURATION = float(sys.argv[1]) if len(sys.argv) > 1 else 60

name = next((n for n in mido.get_input_names() if "MPK mini" in n), None)
if name is None:
    sys.exit(f"MPK not found; inputs: {mido.get_input_names()}")

stats = defaultdict(lambda: {"count": 0, "values": [], "first": None})
t0 = time.monotonic()
print(f"listening on {name!r} for {DURATION:.0f}s", flush=True)

with mido.open_input(name) as port:
    while time.monotonic() - t0 < DURATION:
        for msg in port.iter_pending():
            t = time.monotonic() - t0
            print(f"{t:7.3f}  {msg}", flush=True)
            if msg.type in ("note_on", "note_off"):
                key, val = (msg.type, msg.channel, msg.note), msg.velocity
            elif msg.type == "control_change":
                key, val = (msg.type, msg.channel, msg.control), msg.value
            elif msg.type == "pitchwheel":
                key, val = (msg.type, msg.channel), msg.pitch
            elif msg.type == "program_change":
                key, val = (msg.type, msg.channel), msg.program
            elif msg.type == "polytouch":
                key, val = (msg.type, msg.channel, msg.note), msg.value
            elif msg.type == "aftertouch":
                key, val = (msg.type, msg.channel), msg.value
            else:
                key, val = (msg.type,), None
            s = stats[key]
            s["count"] += 1
            if s["first"] is None:
                s["first"] = t
            if val is not None:
                s["values"].append(val)
        time.sleep(0.002)

print("\n=== summary (sorted by first appearance) ===")
for key, s in sorted(stats.items(), key=lambda kv: kv[1]["first"]):
    v = s["values"]
    if v:
        distinct = sorted(set(v))
        shown = distinct if len(distinct) <= 12 else f"{len(distinct)} distinct"
        print(f"{str(key):40s} n={s['count']:4d}  min={min(v):6d} max={max(v):6d}  values={shown}")
    else:
        print(f"{str(key):40s} n={s['count']:4d}")

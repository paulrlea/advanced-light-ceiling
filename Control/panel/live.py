"""What the ceiling is doing right now, for the live block on the default page.

Reads the same `# dmx` cue lines the room lighting uses (see Control/dmx/engine.Cue), so the
panel needs no new firmware command: kick count and age, bass energy, the palette colour and the
brightness. No Qt here; the UI polls `version` and repaints when it moves.
"""

import math
import statistics
import threading
import time

FRESH_S = 0.75              # cues older than this mean the ceiling has stopped talking
KICK_WINDOW = 9             # kicks kept for the tempo estimate
MIN_BEAT_S, MAX_BEAT_S = 0.27, 1.5   # 40-222 BPM; intervals outside are fills or gaps


class LiveState:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.version = 0
        self.received = -1e9
        self.session = None
        self.sequence = None
        self.hits = None
        self.kicks = 0              # kicks seen since the panel started
        self.kick_at = -1e9
        self.kick_times = []
        self.bass = 0.0
        self.rgb = (0.0, 0.0, 0.0)
        self.brightness = 0.0
        self.effect = None

    def feed(self, line):
        """One `# dmx 1|2 ...` reply. Returns True if it was a cue."""
        parts = line.split()
        if len(parts) < 15 or parts[:2] != ["#", "dmx"] or parts[2] not in ("1", "2"):
            return False
        try:
            session = parts[3]
            seq, hits = int(parts[5]), int(parts[6])
            age, bass, r, g, b = (float(x) for x in parts[7:12])
            effect, brightness = int(parts[12]), float(parts[14])
        except ValueError:
            return False
        if not all(math.isfinite(x) for x in (age, bass, r, g, b, brightness)):
            return False
        now = self.clock()
        with self.lock:
            if session != self.session or self.hits is None or now - self.received > FRESH_S:
                self.hits = hits                # baseline: never count a stale hit on reconnect
            elif hits != self.hits:
                delta = (hits - self.hits) & 0xffffffff
                if 0 < delta < 64 and age < 0.5:
                    at = now - age
                    self.kicks += delta
                    self.kick_at = at
                    self.kick_times = (self.kick_times + [at])[-KICK_WINDOW:]
                self.hits = hits
            if seq != self.sequence or session != self.session:
                self.received = now
            self.session, self.sequence = session, seq
            self.bass = max(0.0, min(1.0, bass))
            self.rgb = tuple(max(0.0, min(1.0, v)) for v in (r, g, b))
            self.brightness = max(0.0, min(1.0, brightness))
            self.effect = effect
            self.version += 1
        return True

    def fresh(self):
        return self.clock() - self.received < FRESH_S

    def kick_flash(self):
        """1 at a kick, fading to 0 over 0.25 s."""
        return max(0.0, 1.0 - (self.clock() - self.kick_at) / 0.25)

    def bpm(self):
        """Median kick interval as a tempo, or None until there are a few steady kicks.
        Intervals that are near double a beat (a skipped kick) count as two beats."""
        with self.lock:
            times = list(self.kick_times)
        if len(times) < 4 or self.clock() - times[-1] > 4 * MAX_BEAT_S:
            return None
        gaps = [b - a for a, b in zip(times, times[1:])]
        base = statistics.median(gaps)
        beats = []
        for gap in gaps:
            n = max(1, round(gap / base)) if base > 0 else 1
            if MIN_BEAT_S <= gap / n <= MAX_BEAT_S:
                beats.append(gap / n)
        if len(beats) < 3:
            return None
        return 60.0 / statistics.median(beats)

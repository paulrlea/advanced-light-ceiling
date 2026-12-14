"""Room lighting: looks in, a 512-channel DMX frame out. No Qt, no I/O.

Colour comes from the ceiling's palette (never from how bright the LEDs are), so a dark ceiling
effect can't black out the room. Each look sets a floor the lights never drop below; kicks push
them up from there. Only a held Blackout makes the room dark.
"""
import colorsys
import math

from . import profiles
from .config import validate, theme_colors as patch_theme_colors

LOOKS = ("chill", "groove", "party", "hype")
LOOK_NAMES = {"chill": "Chill", "groove": "Groove", "party": "Party", "hype": "Hype"}

# floor: lowest level · push: how far a kick lifts towards full · colour: how fixtures pick
# palette colours · move: scanner movement · size: share of the scanner's travel used ·
# period: seconds per sweep/circle · fx: lasers on · white: white flash on big kicks
LOOK_SPEC = {
    "chill":  dict(floor=0.60, push=0.0, colour="drift", move="sweep", size=0.3, period=20, fx=False, white=0.0),
    "groove": dict(floor=0.65, push=0.35, colour="spread", move="sweep", size=0.5, period=10, fx=False, white=0.0),
    "party":  dict(floor=0.50, push=0.70, colour="bar", move="circle", size=0.7, period=6, fx=True, white=0.0),
    "hype":   dict(floor=0.35, push=1.00, colour="kick", move="step", size=0.9, period=4, fx=True, white=0.7),
}
PUMP_S = 0.3            # a kick's lift falls back over this
WHITE_S = 0.15          # a white hit fades over this
CROSSFADE_S = 0.5       # switching looks blends levels over this
MIN_LEVEL = 0.06        # mod wheel at the bottom still glows
STROBE_BPM = 128.0      # the ceiling's default strobe rate; the panel keeps it in step with K1
STROBE_DUTY = 0.15      # lit fraction of each beat, as on the ceiling (Show::kStrobeDuty)
DEFAULT_PALETTE = ((1.0, 0.2, 0.05), (1.0, 0.0, 0.5), (0.3, 0.0, 1.0), (0.0, 0.6, 1.0))


class Cue:
    """The ceiling's `# dmx 1|2 ...` replies: kicks and bass. Never replays hits on reconnect."""

    def __init__(self):
        self.session = None
        self.hits = None
        self.received = -1e9
        self.bass = 0.0
        self.kicks = 0              # kicks accepted since start
        self.kick_at = -1e9
        self.kick_bass = 0.0        # bass at the last kick
        self.kick_times = []

    def feed(self, line, now):
        parts = line.split()
        if len(parts) < 15 or parts[:2] != ["#", "dmx"] or parts[2] not in ("1", "2"):
            return False
        try:
            session, hits = parts[3], int(parts[6])
            age, bass = float(parts[7]), float(parts[8])
        except ValueError:
            return False
        if not (math.isfinite(age) and math.isfinite(bass)):
            return False
        bass = max(0.0, min(1.0, bass))
        if session != self.session or self.hits is None or not self.fresh(now):
            self.hits = hits
        elif hits != self.hits:
            delta = (hits - self.hits) & 0xffffffff
            if 0 < delta < 64 and age < 0.5:
                self.kicks += delta
                self.kick_at = now - age
                self.kick_bass = bass
                self.kick_times = (self.kick_times + [self.kick_at])[-32:]
            self.hits = hits
        self.session, self.received, self.bass = session, now, bass
        return True

    def fresh(self, now):
        return now - self.received < 0.75

    def kick_rate(self, now, window=8.0):
        recent = [t for t in self.kick_times if now - t < window]
        return len(recent) / window


def saturate(rgb):
    """Full-brightness version of a colour, so dark palette entries still light the room."""
    top = max(rgb)
    if top <= 0.01:
        return (1.0, 1.0, 1.0)
    return tuple(c / top for c in rgb)


def palette_at(palette, position):
    """Colour at a position around a cyclic palette (0-1 wraps), blended between entries."""
    n = len(palette)
    x = (position % 1.0) * n
    i = int(x) % n
    t = x - int(x)
    a, b = palette[i], palette[(i + 1) % n]
    return tuple(p + (q - p) * t for p, q in zip(a, b))


def nearest_slot(table, rgb):
    return min(table, key=lambda slot: sum((a - b) ** 2 for a, b in zip(slot[1], rgb)))[0]


class Engine:
    def __init__(self, config):
        self.config = validate(config)
        self.look = "groove"
        self.auto = False
        self.auto_look = "groove"
        self.chase = False
        self.strobe = False
        self.strobe_bpm = STROBE_BPM
        self._strobe_since = None   # phase starts at the press, like the ceiling's
        self._strobe_beat = -1
        self._strobe_lit = False
        self.blackout = False
        self.brightness = 1.0
        self.hit = 0.0              # pitch wheel: +1 white flash, -1 dip
        self.palette = DEFAULT_PALETTE
        self.cue = Cue()
        self.identify = {}          # fixture index -> until (monotonic)
        self.positions = {}
        self.step = {}
        self.outputs = []           # per fixture: (rgb, level) as last rendered, for the screen
        self._look_from = None
        self._look_at = -1e9
        self._levels = {}
        self._last = None
        self._kicks_seen = 0
        self._auto_candidate = (None, 0.0)
        self._auto_since = -1e9

    # -- controls ------------------------------------------------------------------------
    def set_look(self, look, now):
        if look not in LOOKS:
            raise ValueError(f"Unknown look {look!r}")
        self.auto = False
        self._switch(look, now)

    def _switch(self, look, now):
        if look != self.current_look():
            self._look_from = self.current_look()
            self._look_at = now
        if self.auto:
            self.auto_look = look
        else:
            self.look = look

    def set_auto(self, on, now):
        if on and not self.auto:
            self.auto_look = self.look
            self._auto_since = now
        elif not on and self.auto:
            self.look = self.auto_look
        self.auto = bool(on)

    def set_palette(self, colors):
        colors = tuple(tuple(max(0.0, min(1.0, float(c))) for c in rgb) for rgb in colors if len(rgb) == 3)
        self.palette = colors or DEFAULT_PALETTE

    def current_look(self):
        return self.auto_look if self.auto else self.look

    # -- auto ----------------------------------------------------------------------------
    def _run_auto(self, now):
        """Pick a look from kick rate and bass, changing only on a kick and never more often
        than every 8 s, so it follows the energy of the music without flickering between looks."""
        rate = self.cue.kick_rate(now)
        energy = 0.6 * min(1.0, rate / 2.2) + 0.4 * self.cue.kick_bass
        if not self.cue.fresh(now) or rate < 0.25:
            wanted = "chill"
        elif energy < 0.45:
            wanted = "groove"
        elif energy < 0.72:
            wanted = "party"
        else:
            wanted = "hype"
        candidate, since = self._auto_candidate
        if wanted != candidate:
            self._auto_candidate = (wanted, now)
            return
        kicked = now - self.cue.kick_at < 0.05 or wanted == "chill"
        if (wanted != self.auto_look and now - since >= 4 and now - self._auto_since >= 8 and kicked):
            self._switch(wanted, now)
            self._auto_since = now

    # -- rendering -----------------------------------------------------------------------
    def _strobe_phase(self, now):
        """White for STROBE_DUTY of each beat at strobe_bpm, counted from the press. Same rule as
        the ceiling firmware, so a beat whose flash falls between frames still lights one frame."""
        if not self.strobe:
            self._strobe_since, self._strobe_beat, self._strobe_lit = None, -1, False
            return False
        if self._strobe_since is None:
            self._strobe_since = now
        beats = max(0.0, now - self._strobe_since) * max(1.0, float(self.strobe_bpm)) / 60.0
        beat = math.floor(beats)
        in_flash = beats - beat < STROBE_DUTY
        new_beat = beat != self._strobe_beat
        self._strobe_lit = (in_flash and not new_beat) if self._strobe_lit else (in_flash or new_beat)
        self._strobe_beat = beat
        return self._strobe_lit

    def _look_level(self, spec, pump):
        return spec["floor"] + (1 - spec["floor"]) * spec["push"] * pump

    def render(self, now, dark=False):
        dt = 0.0 if self._last is None else max(0.0, min(0.1, now - self._last))
        self._last = now
        if self.auto:
            self._run_auto(now)
        look = self.current_look()
        spec = LOOK_SPEC[look]
        fresh = self.cue.fresh(now)
        kicks = self.cue.kicks
        new_kicks = kicks - self._kicks_seen
        self._kicks_seen = kicks
        pump = math.exp(-(now - self.cue.kick_at) / PUMP_S) if fresh else 0.0
        level = self._look_level(spec, pump)
        if self._look_from is not None and now - self._look_at < CROSSFADE_S:
            t = max(0.0, min(1.0, (now - self._look_at) / CROSSFADE_S))
            level = self._look_level(LOOK_SPEC[self._look_from], pump) * (1 - t) + level * t
        white = 0.0
        if spec["white"] and fresh and self.cue.kick_bass >= 0.5:
            white = spec["white"] * math.exp(-(now - self.cue.kick_at) / WHITE_S)
        if self.hit > 0:
            white = max(white, self.hit)
            level = max(level, self.hit)
        elif self.hit < 0:
            level *= 1 + self.hit
        master = MIN_LEVEL + (1 - MIN_LEVEL) * self.brightness
        strobe_on = self._strobe_phase(now)

        frame = bytearray(512)
        fixtures = self.config["fixtures"]
        palette = patch_theme_colors(self.config.get("theme")) or self.palette
        wash = [i for i, f in enumerate(fixtures) if f["group"] == "wash"]
        self.outputs = [((0.0, 0.0, 0.0), 0.0)] * len(fixtures)
        beam_index = 0
        for index, f in enumerate(fixtures):
            profile = profiles.get(f["profile"])
            slot = wash.index(index) if index in wash else index
            count = max(1, len(wash))
            # Colour for this fixture.
            if self.chase:
                rgb = colorsys.hsv_to_rgb(((slot + kicks) % count) / count if count > 1 else (kicks % 6) / 6, 1, 1)
            elif spec["colour"] == "drift":
                rgb = palette_at(palette, now / 40)
            elif spec["colour"] == "spread":
                rgb = palette_at(palette, slot / count + now / 60)
            elif spec["colour"] == "bar":
                rgb = palette_at(palette, slot / count + (kicks // 4) * 0.25)
            else:
                rgb = palette_at(palette, slot / count + kicks * 0.25)
            rgb = saturate(rgb)
            if white:
                rgb = tuple(c + (1 - c) * white for c in rgb)
            out = level
            if f["group"] == "fx" and not (spec["fx"] or self.hit > 0.5):
                out = 0.0
            if self.strobe:
                rgb, out = (1.0, 1.0, 1.0), (1.0 if strobe_on else 0.0)
            until = self.identify.get(index)
            identifying = until is not None and now < until
            if until is not None and not identifying:
                self.identify.pop(index, None)
            if identifying:         # setup page: flash this fixture white at full so you can find it
                rgb, out = (1.0, 1.0, 1.0), (1.0 if int(now * 4) % 2 == 0 else 0.0)
            else:
                out *= master
            cut = self.blackout or dark or not f["enabled"]
            if cut:
                out = 0.0
            # Smooth level: instant rise, short fall, so hits punch and nothing flickers.
            previous = self._levels.get(index, out)
            if out < previous and not self.strobe and not identifying and not cut:
                out = previous + (out - previous) * (1 - math.exp(-dt / 0.08))
            self._levels[index] = out
            self.outputs[index] = (rgb, out)
            position = None
            if "pan" in profile["channels"] or "tilt" in profile["channels"]:
                position = self._move(index, f, profile, spec, now, dt, beam_index,
                                      new_kicks if fresh else 0, moving=out > 0)
                beam_index += 1
            values = self._channels(profile, rgb, out, position)
            start = f["address"] - 1
            frame[start:start + len(values)] = values
        return bytes(frame)

    def _move(self, index, f, profile, spec, now, dt, beam_index, new_kicks, moving):
        pan_lo, pan_hi = f.get("pan_range", profile.get("pan_range", [0.0, 1.0]))
        tilt_lo, tilt_hi = f.get("tilt_range", profile.get("tilt_range", [0.0, 1.0]))
        direction = 1 if beam_index % 2 == 0 else -1
        phase = now * 2 * math.pi / spec["period"]
        x = y = 0.0
        if spec["move"] in ("sweep", "circle"):
            x = math.sin(phase) * direction
            if spec["move"] == "circle":
                y = math.cos(phase)
        elif spec["move"] == "step":
            # Walk back and forth across the travel, one step per kick.
            pos, way = self.step.get(index, (0.0, direction))
            pos += new_kicks * 0.25 * way
            while abs(pos) > 1:
                pos = (2 if pos > 0 else -2) - pos
                way = -way
            self.step[index] = (pos, way)
            x = pos
        target = []
        for value, lo, hi, invert in ((x, pan_lo, pan_hi, f.get("pan_invert")),
                                      (y, tilt_lo, tilt_hi, f.get("tilt_invert"))):
            u = 0.5 + 0.5 * spec["size"] * value
            if invert:
                u = 1 - u
            target.append(lo + u * (hi - lo))
        previous = self.positions.get(index, target)
        if not moving:
            target = previous
        slew = 0.15 * dt
        position = [a + max(-slew, min(slew, b - a)) for a, b in zip(previous, target)]
        self.positions[index] = position
        return position

    @staticmethod
    def _channels(profile, rgb, level, position):
        r, g, b = rgb
        jobs = profile["channels"]
        has_dimmer = "dimmer" in jobs
        w = 0.0
        if "white" in jobs:
            w = min(r, g, b)
            r, g, b = r - w, g - w, b - w
        scale = 1.0 if has_dimmer else level
        if level <= 0.002:
            r = g = b = w = 0.0     # dark means every channel dark, not just the dimmer
        low, high = profile.get("dimmer_range", [0, 255])
        pan, tilt = (int(round(max(0.0, min(1.0, v)) * 65535)) for v in (position or (0.5, 0.5)))
        out = []
        for job in jobs:
            if job == "dimmer":
                value = 0 if level <= 0.002 else round(low + (high - low) * level)
            elif job == "red":
                value = round(255 * r * scale)
            elif job == "green":
                value = round(255 * g * scale)
            elif job == "blue":
                value = round(255 * b * scale)
            elif job == "white":
                value = round(255 * w * scale)
            elif job == "color_wheel":
                value = nearest_slot(profile["color_wheel"], rgb)
            elif job == "pan":
                value = pan >> 8
            elif job == "pan_fine":
                value = pan & 255
            elif job == "tilt":
                value = tilt >> 8
            elif job == "tilt_fine":
                value = tilt & 255
            elif job.startswith("fixed:"):
                value = int(job[6:])
            else:
                value = 0       # amber, uv, strobe, speed, gobo: held at 0 (open)
            out.append(max(0, min(255, value)))
        return bytes(out)

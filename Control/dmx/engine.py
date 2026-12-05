"""Pure DMX rendering; no GUI, device I/O, or second audio detector."""
import math
import copy
from .config import validate, number, integer, sample_plan
from . import profiles

MOVEMENTS = ("Hold", "Sweep", "Circle", "Kick step", "Manual")

SCENES = {
    "Ambient": dict(pulse=0.0, movement="Hold", size=0.0, period=8.0, chase=False),
    "Groove": dict(pulse=0.7, movement="Sweep", size=0.6, period=8.0, chase=False),
    "Chase": dict(pulse=0.3, movement="Circle", size=0.5, period=6.0, chase=True),
    "Build": dict(pulse=1.0, movement="Sweep", size=0.8, period=3.0, chase=False),
}


def defaults():
    return dict(master=0.5, pars=1.0, scanners=0.5, pulse=0.0, movement="Hold",
                size=0.0, period=8.0, kick_step=0.05, chase=False, follow=True, color=[1.0, 0.25, 0.05],
                blackout=False, laser=0.25, laser_group=0, laser_pattern=0,
                laser_size=128, laser_rotation=0, laser_x=64, laser_y=64,
                laser_effect=0, laser_speed=2, laser_follow=True, laser_color=5,
                manual_positions={})


def validate_settings(values):
    result = defaults()
    if set(values) - set(result):
        raise ValueError("Unknown room setting")
    result.update(copy.deepcopy(values))
    if not isinstance(result["manual_positions"], dict):
        raise ValueError("Manual positions must be a mapping")
    for name, position in result["manual_positions"].items():
        if not isinstance(name, str) or not isinstance(position, (list, tuple)) or len(position) != 2:
            raise ValueError("Manual positions need fixture names and pan/tilt pairs")
        for value in position:
            number(value, 0, 1, "Manual position")
    for key in ("master", "pars", "scanners", "pulse", "size", "laser"):
        number(result[key], 0, 1, key)
    for key in ("laser_group", "laser_pattern", "laser_size", "laser_effect", "laser_speed"):
        integer(result[key], 0, 255, key)
    for key in ("laser_rotation", "laser_x", "laser_y"):
        integer(result[key], 0, 127, key)
    integer(result["laser_color"], 0, 69, "Laser color")
    number(result["period"], 2, 60, "Motion period")
    number(result["kick_step"], 0.01, 0.25, "Step per kick")
    if result["movement"] not in MOVEMENTS:
        raise ValueError("Unknown movement")
    for key in ("chase", "follow", "blackout", "laser_follow"):
        if type(result[key]) is not bool:
            raise ValueError(f"Invalid {key}")
    if len(result["color"]) != 3:
        raise ValueError("Color needs RGB")
    for value in result["color"]:
        number(value, 0, 1, "Color")
    return result


class Cue:
    """dmx v1: session, milliseconds, audio sequence, bass-hit count, hit age,
    bass energy, representative palette RGB, effect, active palette, brightness.
    Device time detects old frames; host monotonic time measures freshness.
    """
    def __init__(self):
        self.session = None
        self.ms = self.sequence = self.hits = 0
        self.received = -1e9
        self.hit_at = -1e9
        self.rgb = (1.0, 0.25, 0.05)
        self.brightness = 1.0
        self.kick_events = 0  # accepted fresh events, never replayed across reconnects
        self.par_rgb = None

    def feed(self, line, now):
        parts = line.split()
        # v1: 15 fields. v2: the same plus RGB for each of 1-12 requested sample points.
        extra = len(parts) - 15
        if not ((extra == 0 and parts[:3] == ["#", "dmx", "1"]) or
                (parts[:3] == ["#", "dmx", "2"] and extra % 3 == 0 and 3 <= extra <= 36)):
            return False
        try:
            session = parts[3]
            ms, seq, hits = (int(x) for x in parts[4:7])
            age, bass, r, g, b = (float(x) for x in parts[7:12])
            effect, palette = int(parts[12]), int(parts[13])
            brightness = float(parts[14])
            spatial = [float(x) for x in parts[15:]]
            if not all(math.isfinite(x) and 0 <= x <= 1 for x in spatial):
                return False
            if not all(math.isfinite(x) for x in (age, bass, r, g, b, brightness)):
                return False
            if min(ms, seq, hits, age, effect, palette) < 0 or not all(
                    0 <= x <= 1 for x in (bass, r, g, b, brightness)):
                return False
        except ValueError:
            return False
        new_session = session != self.session
        if not new_session and ((ms - self.ms) & 0xffffffff) >= 0x80000000:
            return False
        if not new_session and seq == self.sequence:
            return False  # a stalled analyzer is not fresh audio
        if new_session or not self.fresh(now):
            self.hit_at = -1e9  # baseline; never replay a hit on reconnect
        elif hits != self.hits and age < 0.5:
            delta = (hits - self.hits) & 0xffffffff
            if delta < 0x80000000:  # wrapping forward counter, not a reset/backwards jump
                self.hit_at = now - age
                self.kick_events += delta
        self.session, self.ms, self.sequence, self.hits = session, ms, seq, hits
        self.received, self.rgb, self.brightness = now, (r, g, b), brightness
        self.par_rgb = [tuple(spatial[i:i+3]) for i in range(0, len(spatial), 3)] if spatial else None
        return True

    def fresh(self, now):
        return now - self.received < 0.75


def color_channels(f, intensity, rgb):
    """DMX values for a colour fixture, following its profile's channel layout. Fixtures with a
    master dimmer get full-scale colour and the level on the dimmer; the rest get the level folded
    into the colour. RGBW fixtures move the common white part of the colour onto W."""
    layout = profiles.PROFILES[f["kind"]]["layout"]
    r, g, b = rgb
    w = 0.0
    if "w" in layout:
        w = min(r, g, b)
        r, g, b = r - w, g - w, b - w
    scale = 1.0 if "dim" in layout else intensity
    values = dict(dim=intensity, r=r*scale, g=g*scale, b=b*scale, w=w*scale)
    return bytes(max(0, min(255, round(255*values[c]))) if c in values else f[c] for c in layout)


# Selected whole-color slots from the Martin table, avoiding split/rotation ranges.
WHEEL = ((0, (1, 1, 1)), (26, (1, 0, 0)), (50, (1, 0.4, 0)),
         (58, (1, 1, 0)), (74, (0, 1, 0)), (90, (0, 1, 1)),
         (114, (0, 0, 1)), (18, (1, 0, 1)))
MANUAL_PAN_SPEED = 0.2  # fraction of the full DMX travel per second
FINE_AIM_SPEED = 0.01


class Engine:
    def __init__(self, config):
        self.config = validate(config)
        self.settings = defaults()
        self.cue = Cue()
        self.wheel = 0
        self.wheel_at = -1e9
        self.positions = {}
        self.last_at = None
        self._last_kick_events = 0
        self._step_targets = {}
        self._step_directions = {}
        self._par_colors = {}
        self.sample_groups = sample_plan(self.config)[1]
        self.manual_selection = "both"
        self.manual_pan = 0.0
        self.manual_fine = False

    def update(self, values):
        settings = validate_settings({**self.settings, **values})
        if settings["movement"] != self.settings["movement"]:
            self.manual_pan = 0.0
            if settings["movement"] == "Manual" and "manual_positions" not in values:
                settings["manual_positions"] = {
                    f["name"]: list(self.positions.get(i, [
                        (f[axis+"_min"] + f[axis+"_max"]) / 2 for axis in ("pan", "tilt")]))
                    for i, f in enumerate(self.config["fixtures"]) if f["kind"] == "scanner"}
            self._step_targets.clear()
            self._step_directions.clear()
            self._last_kick_events = self.cue.kick_events
        self.settings = settings

    def aim(self, selection=None, pan=None, tilt=None, fine=None):
        if selection is not None:
            if selection not in ("1", "2", "both"):
                raise ValueError("Select scanner 1, 2 or both")
            self.manual_selection, self.manual_pan = selection, 0.0
        if fine is not None:
            self.manual_fine = bool(fine)
        if pan is not None:
            self.manual_pan = number(pan, -1, 1, "Manual pan speed")
        if tilt is not None:
            number(tilt, 0, 1, "Manual tilt")
            if self.settings["movement"] == "Manual":
                for i, f in enumerate(f for f in self.config["fixtures"] if f["kind"] == "scanner"):
                    if self.manual_selection not in ("both", str(i+1)) or not f["enabled"]:
                        continue
                    position = self.settings["manual_positions"].setdefault(f["name"], [
                        (f[axis+"_min"]+f[axis+"_max"])/2 for axis in ("pan", "tilt")])
                    value = 1-tilt if f["tilt_invert"] else tilt
                    position[1] = f["tilt_min"] + value*(f["tilt_max"]-f["tilt_min"])

    def nudge(self, axis, delta):
        if axis not in ("pan", "tilt"):
            raise ValueError("Unknown aiming axis")
        if self.settings["movement"] != "Manual":
            return
        slot = 0 if axis == "pan" else 1
        for i, f in enumerate(f for f in self.config["fixtures"] if f["kind"] == "scanner"):
            if self.manual_selection not in ("both", str(i+1)) or not f["enabled"]:
                continue
            position = self.settings["manual_positions"].setdefault(f["name"], [
                (f[a+"_min"]+f[a+"_max"])/2 for a in ("pan", "tilt")])
            step = 0.001 if self.manual_fine else 0.01
            sign = -1 if f[axis+"_invert"] else 1
            position[slot] = max(f[axis+"_min"], min(f[axis+"_max"], position[slot]+delta*step*sign))

    def render(self, now, dark=False, channel_limit=512):
        s = self.settings
        dark = dark or s["blackout"]
        fresh = self.cue.fresh(now)
        if dark or (s["follow"] and not fresh):
            self.manual_pan = 0.0
        steps = self.cue.kick_events - self._last_kick_events
        self._last_kick_events = self.cue.kick_events
        if s["movement"] != "Kick step" or dark or not fresh:
            steps = 0
            self._step_targets.clear()
        rgb = self.cue.rgb if s["follow"] else s["color"]
        # A following rig goes dark if its authoritative ceiling link is stale.
        level = 0 if dark or (s["follow"] and not fresh) else s["master"]
        if s["follow"]:
            level *= self.cue.brightness
        pulse = math.exp(-max(0, now - self.cue.hit_at) / 0.18) if fresh else 0
        beat = self.cue.hits
        selected = min(WHEEL, key=lambda item: sum((a-b)**2 for a, b in zip(item[1], rgb)))[0]
        if now - self.wheel_at >= 1.0 and selected != self.wheel:
            self.wheel, self.wheel_at = selected, now
        dt = 0 if self.last_at is None else min(0.1, max(0, now - self.last_at))
        self.last_at = now
        frame = bytearray(512)
        par_index = scanner_index = 0
        color_count = sum(1 for f in self.config["fixtures"] if profiles.is_color(f["kind"]) and f["enabled"]) or 1
        chase_slot = 0
        for index, f in enumerate(self.config["fixtures"]):
            offset = f["address"] - 1
            count = profiles.channels(f["kind"])
            if offset + count > channel_limit:
                par_index += profiles.is_color(f["kind"])
                scanner_index += f["kind"] == "scanner"
                continue
            intensity = level * f["trim"] if f["enabled"] else 0
            if profiles.is_color(f["kind"]):
                samples = self.cue.par_rgb
                group = self.sample_groups[par_index] if par_index < len(self.sample_groups) else []
                if s["follow"] and samples is not None and group and max(group) < len(samples):
                    # A row fixture averages its row; a point fixture has a group of one.
                    picked = [samples[i] for i in group]
                    par_rgb = tuple(sum(c[k] for c in picked) / len(picked) for k in range(3))
                else:
                    par_rgb = rgb
                # Smooth nearby pixel changes without averaging the whole ceiling together.
                previous = self._par_colors.get(index, par_rgb)
                # Rise at once, fall over 80 ms: a bar landing for two frames still punches,
                # and the fade hides sampling flicker.
                alpha = 1-math.exp(-dt/0.08)
                par_rgb = tuple(b if b > a else a+(b-a)*alpha for a, b in zip(previous, par_rgb))
                self._par_colors[index] = par_rgb
                intensity *= s["pars"] * (1 - s["pulse"] + s["pulse"] * pulse)
                if s["chase"] and f["enabled"]:
                    if chase_slot != beat % color_count:
                        intensity *= 0.15
                    chase_slot += 1
                frame[offset:offset+count] = color_channels(f, intensity, par_rgb)
                par_index += 1
            elif profiles.role(f["kind"]) == "laser":
                colors = (("white", (1,1,1)), ("red", (1,0,0)), ("blue", (0,0,1)),
                          ("pink", (1,0,1)), ("cyan", (0,1,1)), ("yellow", (1,1,0)), ("green", (0,1,0)))
                key = min(colors, key=lambda item: sum((a-b)**2 for a,b in zip(item[1], rgb)))[0]
                color = f["color_"+key] if s["laser_follow"] else s["laser_color"]
                x, y = s["laser_x"], s["laser_y"]
                if s["movement"] == "Kick step":
                    x = self._step_targets.get(index, x)
                    if steps and f["enabled"]:
                        width = 127*s["size"]
                        low = max(0, s["laser_x"]-width/2)
                        high = min(127, s["laser_x"]+width/2)
                        width = high-low
                        if width > 0:
                            direction = self._step_directions.get(index, 1)
                            start = max(low,min(high,x))-low
                            phase = ((start if direction>0 else 2*width-start)+steps*s["kick_step"]*width)%(2*width)
                            x = low+(phase if phase<=width else 2*width-phase)
                            self._step_directions[index] = 1 if phase<width else -1
                    self._step_targets[index] = x
                intensity *= s["laser"]
                # 0..9 is off. Keep on-range dimming separate from blackout.
                dimmer = 0 if intensity <= 0 else 10+round(245*intensity)
                frame[offset:offset+16] = bytes([dimmer, color, 0, s["laser_group"],
                    s["laser_pattern"], s["laser_effect"], s["laser_speed"], s["laser_size"],
                    0, s["laser_rotation"], 0, 0, round(x), y, 0, 0])
            else:
                intensity *= s["scanners"]
                phase = now * 2 * math.pi / s["period"]
                direction = 1 if scanner_index % 2 == 0 else -1
                moving = f["enabled"] and not dark and (not s["follow"] or fresh)
                if s["movement"] == "Kick step":
                    moving = moving and fresh  # kicks require live cues even with a fixed color
                x = math.sin(phase) * direction if s["movement"] in ("Sweep", "Circle") and moving else 0
                y = math.cos(phase) if s["movement"] == "Circle" and moving else 0
                target = []
                for axis, value in (("pan", x), ("tilt", y)):
                    u = 0.5 + 0.5 * s["size"] * value
                    if f[axis + "_invert"]:
                        u = 1 - u
                    target.append(f[axis+"_min"] + u * (f[axis+"_max"] - f[axis+"_min"]))
                previous = self.positions.get(index, target)
                pan_slew = tilt_slew = 0.1
                if s["movement"] == "Manual":
                    pan_slew = FINE_AIM_SPEED if self.manual_fine else MANUAL_PAN_SPEED
                    tilt_slew = FINE_AIM_SPEED if self.manual_fine else tilt_slew
                    target = list(s["manual_positions"].get(f["name"], previous))
                    if moving and self.manual_selection in ("both", str(scanner_index+1)):
                        target[0] += self.manual_pan * pan_slew * dt * (-1 if f["pan_invert"] else 1)
                    target = [max(f[axis+"_min"], min(f[axis+"_max"], v))
                              for axis, v in zip(("pan", "tilt"), target)]
                    s["manual_positions"][f["name"]] = list(target)
                if s["movement"] == "Kick step":
                    target = list(self._step_targets.get(index, previous))
                    if not moving:
                        target = list(previous)
                    elif steps:
                        # Walk pan back and forth, retaining tilt. One kick advances by a
                        # fraction of the selected movement width; reflect at the limits.
                        width = (f["pan_max"]-f["pan_min"]) * s["size"]
                        center = (f["pan_max"]+f["pan_min"])/2
                        low, high = center-width/2, center+width/2
                        travel = self._step_directions.get(index, direction * (-1 if f["pan_invert"] else 1))
                        if width > 0:
                            start = max(low, min(high, target[0]))-low
                            phase = (start if travel > 0 else 2*width-start)
                            phase = (phase + steps*s["kick_step"]*width) % (2*width)
                            target[0] = low + (phase if phase <= width else 2*width-phase)
                            self._step_directions[index] = 1 if phase < width else -1
                    self._step_targets[index] = list(target)
                position = previous if not moving else [a + max(-slew*dt, min(slew*dt, b-a))
                                                  for a, b, slew in zip(previous, target, (pan_slew, tilt_slew))]
                self.positions[index] = position
                pan, tilt = [max(math.ceil(f[axis+"_min"] * 65535),
                                 min(math.floor(f[axis+"_max"] * 65535), round(v * 65535)))
                             for axis, v in zip(("pan", "tilt"), position)]
                dimmer = round(f["dimmer_closed"] + intensity * (f["dimmer_open"]-f["dimmer_closed"]))
                frame[offset:offset+9] = bytes([f["control"], dimmer, self.wheel, 0, 0,
                                               pan >> 8, pan & 255, tilt >> 8, tilt & 255])
                scanner_index += 1
        return bytes(frame)

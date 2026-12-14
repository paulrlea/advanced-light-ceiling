"""The room lighting controller: MPK Bank B, the wheels, the phone page and the patch, in one
place. No Qt; the panel and the web page both call these methods and read `snapshot()`.

Bank B (pads numbered as on the MPK; 1-4 bottom row, 5-8 top row):
    1 Chill   2 Groove   3 Party   4 Hype        (tap: stays on, like a radio button)
    5 Rainbow chase (tap toggles)   6 Strobe (hold)   7 Blackout (hold)   8 Auto (tap toggles)
Wheels: modulation = room brightness, pitch = momentary white flash (up) or dip (down).
"""
import copy
import threading
import time

from . import config as patch
from . import profiles
from .engine import Engine, LOOKS, LOOK_NAMES
from .runtime import Runtime

PADS = {0: ("look", "chill"), 1: ("look", "groove"), 2: ("look", "party"), 3: ("look", "hype"),
        4: ("chase", None), 5: ("strobe", None), 6: ("blackout", None), 7: ("auto", None)}
PAD_LABELS = ("Chill", "Groove", "Party", "Hype", "Rainbow", "Strobe", "Blackout", "Auto")
PITCH_DEADZONE = 0.06
IDENTIFY_S = 4.0


class Room:
    def __init__(self, path, backend="preview", adapter_serial=None, clock=time.monotonic):
        self.path = path
        self.clock = clock
        self.lock = threading.RLock()
        self.engine = Engine(patch.load(path))
        self.runtime = Runtime(self.engine, backend, adapter_serial, lock=self.lock)
        self.backend = backend
        self.version = 0
        self.listeners = []
        self.message = ""
        self.strobe_sync = None     # callable(source, down): links the room strobe to the ceiling
        self.blackout_sync = None   # the same for blackout
        self.palette_sync = None    # callable(index): sets the ceiling's palette (panel link)
        self.palette_index = None   # the ceiling palette the room is following, if known

    # -- notifications ---------------------------------------------------------------------
    def listen(self, callback):
        self.listeners.append(callback)

    def _changed(self):
        self.version += 1
        for callback in list(self.listeners):
            try:
                callback()
            except Exception:
                pass

    # -- inputs ----------------------------------------------------------------------------
    def feed(self, line):
        with self.lock:
            return self.engine.cue.feed(line, self.clock())

    def beat(self):
        """The panel's heartbeat: output goes dark within a second if the panel hangs."""
        self.runtime.beat()

    def apply(self, event):
        """An MPK event routed to the room: Bank B pads, wheels, or a disconnect."""
        from midi_in import Pad, Wheel, Disconnected
        if isinstance(event, Disconnected):
            self.hold("strobe", False)
            self.hold("blackout", False)
            with self.lock:
                self.engine.hit = 0.0
            self._changed()
        elif isinstance(event, Wheel):
            if event.axis == "modulation":
                self.set_brightness(event.value)
            elif event.axis == "pitch":
                self.set_hit(0.0 if abs(event.value) <= PITCH_DEADZONE else event.value)
        elif isinstance(event, Pad) and event.index in PADS:
            self.pad(event.index, event.pressed)

    def pad(self, index, pressed):
        action, value = PADS[index]
        if action == "strobe":
            self.hold("strobe", pressed)
        elif action == "blackout":
            self.hold("blackout", pressed)
        elif not pressed:
            return
        elif action == "look":
            self.set_look(value)
        elif action == "chase":
            self.set_chase(not self.engine.chase)
        elif action == "auto":
            self.set_auto(not self.engine.auto)

    def set_look(self, look):
        with self.lock:
            self.engine.set_look(look, self.clock())
        self._changed()

    def set_auto(self, on):
        with self.lock:
            self.engine.set_auto(bool(on), self.clock())
        self._changed()

    def set_chase(self, on):
        with self.lock:
            self.engine.chase = bool(on)
        self._changed()

    def hold(self, what, down, source="pad"):
        """Strobe or blackout held. When the panel links one to the ceiling (strobe_sync,
        blackout_sync), the hold goes there instead and comes back through set_strobe or
        set_blackout, so the ceiling and the room always do it together."""
        sync = self.strobe_sync if what == "strobe" else self.blackout_sync
        if sync is not None:
            sync(source, bool(down))
            return
        with self.lock:
            setattr(self.engine, what, bool(down))
        self._changed()

    def set_strobe(self, on, bpm=None):
        """Room strobe on or off, at the ceiling's rate (the panel's strobe sync calls this)."""
        with self.lock:
            if bpm:
                self.engine.strobe_bpm = float(bpm)
            self.engine.strobe = bool(on)
        self._changed()

    def set_blackout(self, on):
        with self.lock:
            self.engine.blackout = bool(on)
        self._changed()

    def set_strobe_bpm(self, bpm):
        with self.lock:
            self.engine.strobe_bpm = float(bpm)

    def set_brightness(self, value):
        # No change notice: a wheel sweep sends ~100 of these a second, and the screen's room pane
        # repaints on its own 10 Hz tick. Notifying here made every wheel step relayout the panel,
        # which on the Potato backed up the event queue until the controls froze.
        with self.lock:
            self.engine.brightness = max(0.0, min(1.0, float(value)))

    def set_hit(self, value):
        with self.lock:
            self.engine.hit = max(-1.0, min(1.0, float(value)))

    def set_palette(self, colors, index=None):
        """The ceiling's palette colours (and its index, when known), for the "ceiling" theme."""
        with self.lock:
            self.engine.set_palette(colors)
            changed = index != self.palette_index
            self.palette_index = index
        if changed:
            self._changed()

    # -- patch -----------------------------------------------------------------------------
    def patch(self):
        with self.lock:
            return copy.deepcopy(self.engine.config)

    def save_patch(self, fixtures):
        """Replace the fixture list. Raises ValueError (naming the problem) and changes nothing
        if it doesn't validate. Saves to disk and takes effect on the next frame."""
        with self.lock:
            config = copy.deepcopy(self.engine.config)
            config["fixtures"] = fixtures
            config = patch.save(self.path, config)
            self.engine.config = config
            self.engine.positions.clear()
            self.engine.step.clear()
            self.engine._levels.clear()
            self.engine.identify.clear()
        self._changed()
        return config

    def set_theme(self, name):
        """Room colours: "ceiling" (follow the ceiling's palette) or a fixed theme such as
        "christmas". Saved with the patch, so it survives a restart. When linked to the ceiling,
        a theme the ceiling has as a palette sets the ceiling's palette and the room follows it."""
        if name not in patch.THEMES:
            raise ValueError(f"Theme must be one of {', '.join(patch.THEMES)}")
        if self.palette_sync is not None and name in patch.CEILING_PALETTES:
            self.palette_sync(patch.CEILING_PALETTES[name])
            name = "ceiling"
        with self.lock:
            config = copy.deepcopy(self.engine.config)
            config["theme"] = name
            self.engine.config = patch.save(self.path, config)
        self._changed()

    def identify(self, index):
        with self.lock:
            if not 0 <= index < len(self.engine.config["fixtures"]):
                raise ValueError("No such fixture")
            self.engine.identify[index] = self.clock() + IDENTIFY_S

    # -- state -----------------------------------------------------------------------------
    def snapshot(self):
        with self.lock:
            e = self.engine
            out = self.runtime.snapshot()
            fixtures = []
            for i, f in enumerate(e.config["fixtures"]):
                rgb, level = e.outputs[i] if i < len(e.outputs) else ((0, 0, 0), 0)
                fixtures.append(dict(name=f["name"], group=f["group"], profile=f["profile"],
                                     address=f["address"], enabled=f["enabled"],
                                     rgb=list(rgb), level=level))
            look = e.current_look()
            return dict(look=look, look_name=LOOK_NAMES[look], auto=e.auto, chase=e.chase,
                        strobe=e.strobe, blackout=e.blackout, brightness=e.brightness,
                        fixtures=fixtures, backend=self.backend, connected=out["enabled"],
                        status=out["status"], error=out["error"], cues=e.cue.fresh(self.clock()),
                        pin=e.config["pin"], theme=self._theme(),
                        themes=list(patch.THEMES), version=self.version)

    def _theme(self):
        """The theme the phone shows as chosen: a ceiling palette with a theme's name counts."""
        theme = self.engine.config.get("theme", "ceiling")
        if theme == "ceiling":
            for name, index in patch.CEILING_PALETTES.items():
                if index == self.palette_index:
                    return name
        return theme

    def pad_states(self):
        """(label, state line, appearance) for the eight Bank B pads, in pad order."""
        e = self.engine
        look = e.current_look()
        result = []
        for i, label in enumerate(PAD_LABELS):
            action, value = PADS[i]
            if action == "look":
                on = look == value
                state = ("AUTO" if e.auto else "ON") if on else None
                result.append((label, state, "on" if on else "idle"))
            elif action == "chase":
                result.append((label, "ON" if e.chase else "TAP", "on" if e.chase else "idle"))
            elif action == "strobe":
                result.append((label, "HOLD", "selected" if e.strobe else "reserved"))
            elif action == "blackout":
                result.append((label, "HOLD", "selected" if e.blackout else "reserved"))
            else:
                result.append((label, "ON" if e.auto else "TAP", "on" if e.auto else "idle"))
        return result

    def close(self):
        self.runtime.close()


def profile_list():
    """[(id, name, group, channels)] for the setup page's type list."""
    return [(pid, p["name"], p["group"], len(p["channels"])) for pid, p in profiles.all_profiles().items()]

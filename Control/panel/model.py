"""Panel state: what the controller does, and what gets sent to the ceiling.

No Qt here. The UI subscribes with `listen()` and redraws what changed; the link receives
`set` commands. This module is the one the headless checks exercise.
"""

import json
import pathlib
import re
import time
from dataclasses import dataclass, field

import labels
from midi_in import Joy, Key, Knob, Pad, Disconnected

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG_PATH = ROOT / "Control" / "effect_catalog.json"
PRESET_DIR = ROOT / "Control" / "presets"

PAGES = ("effect", "sound", "global")

# Bank A is the effect list. Bank B is everything about the current page, at fixed positions so
# the pads mean the same thing whatever effect is selected:
TOGGLE_PADS = (0, 1, 2, 3)          # on/off settings of the current page (knobs suit these badly)
PRESET_PADS = (4, 5)                # tap to recall, hold to save
KNOB_PAGE_PAD = 6                   # cycles the knobs through effect / sound / global
NEXT_PAGE_PAD = 7                   # paging; else the effect's trigger; else a third preset slot
PRESET_SLOTS = 3                    # the two fixed slots plus pad B8 when it is free
HOLD_S = 1.0                        # press longer than this to save instead of recall
# Quit the panel: hold bank B pads 5 and 6 together. A chord, not a tap sequence, because those
# pads recall presets when tapped; pads pressed as part of the chord do nothing else.
EXIT_CHORD = (("B", 4), ("B", 5))
EXIT_HOLD_S = 2.0
RESTART_MARGIN_S = 2.0              # uptime difference that counts as 'one of us just restarted'

# Bank A: pad 5 is the hold-to-strobe and pad 6 the hold-to-blackout (both live on every page),
# pad 8 pages, so effects take the other five.
STROBE_PAD = 4
BLACKOUT_PAD = 5
EFFECT_PADS = (0, 1, 2, 3, 6)
RESERVED_KNOB = "strobe_bpm"        # K1 on every page, so a strobe is always one move away
KNOBS_PER_PAGE = 7                  # K2-K8; K1 is reserved
ARM_S = 5.0                         # tap a pad to preview, tap again within this to switch
EFFECT_STEP = 0.7                   # joystick push that counts as "next effect"
REARM = 0.1

# Keys: 25 keys from C at octave 0. Black keys choose the ten multi-colour palettes and white keys
# the fifteen colour families, low to high, matching lc/Palette.h's order.
KEYS_BASE_NOTE = 48
BLACK_OFFSETS = (1, 3, 6, 8, 10, 13, 15, 18, 20, 22)
WHITE_OFFSETS = (0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 17, 19, 21, 23, 24)
# Colour settings go before `effect` when the panel resends its state, so re-selecting an effect
# applies the colour mode the same way it did the first time.
COLOR_SETTINGS = ("palette", "color_mode", "color_cycle_s")


def palette_for_note(note):
    """The palette index a key chooses, or None for a note outside the 25 keys."""
    offset = note - KEYS_BASE_NOTE
    if offset in BLACK_OFFSETS:
        return BLACK_OFFSETS.index(offset)
    if offset in WHITE_OFFSETS:
        return len(BLACK_OFFSETS) + WHITE_OFFSETS.index(offset)
    return None


def note_for_palette(index):
    offsets = BLACK_OFFSETS + WHITE_OFFSETS
    return KEYS_BASE_NOTE + offsets[index] if 0 <= index < len(offsets) else None


@dataclass
class Setting:
    name: str
    description: str
    min: float
    max: float
    default: float
    step: float = 0.0
    unit: str = ""
    group: str = "effect"
    value: float = None
    labels: list = None     # a name for each step, e.g. colour modes (shown instead of the number)

    def __post_init__(self):
        if self.value is None:
            self.value = self.default

    @property
    def command(self):
        return f"fx.{self.name}" if self.group == "effect" else self.name

    @property
    def label(self):
        """The name people see: `speed_cm_s` shows as "Speed" (labels.py)."""
        return labels.label_for(self.name)

    @property
    def display_unit(self):
        """The catalog's unit if it has one, else the one the name ends in (`_cm_s` -> cm/s)."""
        return self.unit or labels.unit_for(self.name)

    @property
    def is_toggle(self):
        """On/off settings go on pads: a knob makes a poor switch."""
        return self.step == 1 and self.min == 0 and self.max == 1

    @property
    def nudge(self):
        """How much one knob detent moves this setting."""
        return self.step if self.step else (self.max - self.min) / 100.0

    def clamped(self, value):
        value = min(self.max, max(self.min, value))
        if self.step:
            value = round((value - self.min) / self.step) * self.step + self.min
            value = min(self.max, max(self.min, value))
        return round(value, 6)

    def text(self):
        if self.labels and float(self.value).is_integer() and 0 <= int(self.value - self.min) < len(self.labels):
            return self.labels[int(self.value - self.min)]
        if self.step == 1 and self.min == 0 and self.max == 1:
            return "on" if self.value >= 0.5 else "off"
        unit = self.display_unit
        if self.step >= 1 and float(self.value).is_integer():
            return f"{int(self.value)}{' ' + unit if unit else ''}"
        return f"{self.value:.2f}{' ' + unit if unit else ''}"

    def fraction(self):
        span = self.max - self.min
        return 0.0 if span <= 0 else (self.value - self.min) / span


@dataclass
class Effect:
    index: int
    name: str
    description: str
    settings: list = field(default_factory=list)
    preview: list = field(default_factory=list)   # still frame rows of "#rrggbb" (gen_catalog.py)
    trigger: str = ""                             # pad B8 label, "" if the effect has no trigger
    signature_palette: int = None                 # the effect's own palette index, if it has one


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "effect"


class Model:
    def __init__(self, catalog_path=CATALOG_PATH, link=None, preset_dir=PRESET_DIR):
        catalog = json.loads(pathlib.Path(catalog_path).read_text(encoding="utf-8"))
        self.link = link
        self.preset_dir = pathlib.Path(preset_dir)
        self.effects = [
            Effect(e["index"], e["name"], e["description"],
                   [Setting(group="effect", **p) for p in e["params"]], e.get("preview", []),
                   e.get("trigger", ""), e.get("signature_palette"))
            for e in catalog["effects"]
        ]
        self.started_at = time.monotonic()                # compared with the ceiling's uptime
        self.catalog_hash = catalog.get("catalog_hash")   # see Model.sync_from_device
        self.device_session = None                        # changes when the ceiling restarts
        self.sound = [Setting(group="sound", **p) for p in catalog["sound_params"]]
        self.globals = [Setting(group="global", **p) for p in catalog["global_params"]]
        self.palettes = catalog.get("palettes", [])      # [{index, name, family, colors}]
        self.triggering = False                           # pad B8 held as a trigger
        self.effect_index = 0
        self.armed_effect = None        # (index, armed_at): previewed, waiting for the second tap
        self.strobing = False
        self.strobe_sync = None     # callable(source, on): links the ceiling strobe to the room
        self.blacked_out = False    # blackout held: ceiling output at 0, brightness kept
        self.blackout_sync = None   # callable(source, on): links the ceiling blackout to the room
        self.page = "effect"
        self.knob_bank = 0              # which group of 8 knobs, for pages with many settings
        self.effect_page = 0            # bank A page, when there are more effects than pads
        self.toggle_page = 0            # bank B toggle page, when a page has more than four
        self.bank = "A"
        self.last_knob = None           # (index, time) for highlighting
        self.selected_knob = None       # keyboard fallback: which knob the arrows drive
        self.last_key = None            # (note, velocity, time)
        self.joy = {"left": 0.0, "right": 0.0, "up": 0.0, "down": 0.0}
        self.pads_down = set()
        self.preset_names = [None] * PRESET_SLOTS
        self.modified = False           # values changed since the preset was recalled
        self._message = ""              # one line of feedback for the message lane
        self.message_at = 0.0
        self._armed = {"left": True, "right": True}
        self._pad_down_at = {}
        self._chord_pads = set()        # pads pressed as part of the exit chord: no other action
        self.exit_since = None          # when the exit chord was completed and started holding
        self._boost_base = None
        self._listeners = []
        self._load_preset_names()

    @property
    def message(self):
        return self._message

    @message.setter
    def message(self, text):
        self._message = text
        self.message_at = time.monotonic()

    # -- subscription ----------------------------------------------------------------
    def listen(self, callback):
        self._listeners.append(callback)

    def _emit(self, topic):
        for callback in self._listeners:
            callback(topic)

    # -- state ------------------------------------------------------------------------
    @property
    def effect(self):
        return self.effects[self.effect_index]

    def all_page_settings(self, page=None):
        page = page or self.page
        if page == "effect":
            return self.effect.settings
        return self.sound if page == "sound" else self.globals

    def toggles(self, page=None):
        """The on/off settings of a page: what bank B's pads control."""
        return [s for s in self.all_page_settings(page) if s.is_toggle]

    def knob_banks(self, page=None):
        """How many groups the page needs. K1 is reserved, so a group is seven settings."""
        return max(1, -(-len(self.knob_settings(page)) // KNOBS_PER_PAGE))

    def page_settings(self, page=None):
        """The eight knobs: K1 is always the strobe rate, K2-K8 are the page's own."""
        settings = self.knob_settings(page)
        bank = self.knob_bank if page in (None, self.page) else 0
        bank = min(bank, self.knob_banks(page) - 1)
        group = settings[bank * KNOBS_PER_PAGE:(bank + 1) * KNOBS_PER_PAGE]
        return [self.setting(RESERVED_KNOB, "global")] + group

    def knob_settings(self, page=None):
        """The continuous settings of a page: what K2-K8 control (never the reserved knob)."""
        return [s for s in self.all_page_settings(page)
                if not s.is_toggle and s.name != RESERVED_KNOB]

    # -- what each pad means right now ---------------------------------------------
    def effect_pads(self):
        """Bank A: (effect or None) per pad. Pad 5 strobes, pad 6 blacks out and pad 8 pages, so
        the effects sit on the other five."""
        start = self.effect_page * len(EFFECT_PADS)
        page = self.effects[start:start + len(EFFECT_PADS)]
        pads = [None] * 8
        for slot, effect in zip(EFFECT_PADS, page):
            pads[slot] = effect
        return pads

    def effect_pages(self):
        return max(1, -(-len(self.effects) // len(EFFECT_PADS)))

    def preview_effect(self):
        """What the preview pane shows: the armed effect while one is waiting for its second
        tap, otherwise whatever is running."""
        if self.armed_effect is not None:
            return self.effects[self.armed_effect[0]]
        return self.effect

    def arm_remaining(self):
        """Seconds left to confirm an armed effect, or None."""
        if self.armed_effect is None:
            return None
        left = ARM_S - (time.monotonic() - self.armed_effect[1])
        if left <= 0:
            return None
        return left

    def expire_arm(self):
        """Called from the UI's slow tick; True if an arming window just lapsed."""
        if self.armed_effect is not None and self.arm_remaining() is None:
            self.armed_effect = None
            self.message = "preview timed out"
            return True
        return False

    def preset_pads(self):
        """Which bank B pads are preset slots right now (B8 joins when nothing needs paging)."""
        return PRESET_PADS + ((NEXT_PAGE_PAD,) if self.b8_role() == "preset" else ())

    def b8_role(self):
        if self.knob_banks() > 1 or self.toggle_pages() > 1:
            return "page"
        return "trigger" if self.effect.trigger else "preset"

    def toggle_pads(self):
        """Bank B pads 1-4: the current page's on/off settings, paged if there are more."""
        items = self.toggles()
        start = self.toggle_page * len(TOGGLE_PADS)
        page = items[start:start + len(TOGGLE_PADS)]
        return [page[i] if i < len(page) else None for i in range(len(TOGGLE_PADS))]

    def toggle_pages(self):
        return max(1, -(-len(self.toggles()) // len(TOGGLE_PADS)))

    def setting(self, name, group=None):
        for s in self.effect.settings + self.sound + self.globals:
            if s.name == name and (group is None or s.group == group):
                return s
        return None

    # -- events -----------------------------------------------------------------------
    def apply(self, event):
        if isinstance(event, Disconnected):
            self._strobe(False)
            self._blackout(False)
            self._trigger(False)
            self.pads_down.clear()
            self._pad_down_at.clear()
            self._chord_pads.clear()
            self.exit_since = None
            for direction in self.joy:
                self._joystick(Joy(direction, 0.0))
            self._emit("pads")
        elif isinstance(event, Knob):
            self._knob(event)
        elif isinstance(event, Pad):
            self._pad(event)
        elif isinstance(event, Joy):
            self._joystick(event)
        elif isinstance(event, Key):
            self.last_key = (event.note, event.velocity, time.monotonic()) if event.pressed else None
            if event.pressed:
                self._key(event.note)
            self._emit("keys")

    def _knob(self, event):
        settings = self.page_settings()
        if event.index >= len(settings):
            return
        s = settings[event.index]
        new = s.clamped(s.value + event.delta * s.nudge)
        if new != s.value:
            was = s.text()
            s.value = new
            self.message = f"K{event.index + 1} {s.label} · {was} → {s.text()}"
            self._send(s)
            if s.group == "effect":
                self.modified = True
        self.last_knob = (event.index, time.monotonic())
        self._emit(f"knob:{event.index}")

    def _pad(self, event):
        self.bank = event.bank
        key = (event.bank, event.index)
        trigger_pad = event.bank == "B" and event.index == NEXT_PAGE_PAD and \
            (self.triggering or self.b8_role() == "trigger")
        if event.pressed:
            self.pads_down.add(key)
            self._pad_down_at[key] = time.monotonic()
            if all(pad in self.pads_down for pad in EXIT_CHORD):
                self._chord_pads.update(EXIT_CHORD)
                self.exit_since = time.monotonic()
                self.message = f"hold to exit the panel ({EXIT_HOLD_S:.0f} s)"
                self._emit("pads")
                return
            if event.bank == "A" and event.index == STROBE_PAD:
                self._strobe(True)
            elif event.bank == "A" and event.index == BLACKOUT_PAD:
                self._blackout(True)
            elif trigger_pad:
                self._trigger(True, event.velocity)
            self._emit("pads")
            return
        self.pads_down.discard(key)
        held = time.monotonic() - self._pad_down_at.get(key, time.monotonic())
        if key in self._chord_pads:
            self._chord_pads.discard(key)
            if self.exit_since is not None:
                self.exit_since = None
                self.message = "exit cancelled"
            self._emit("pads")
            return
        if event.bank == "A" and event.index == STROBE_PAD:
            self._strobe(False)
            self._emit("pads")
            return
        if event.bank == "A" and event.index == BLACKOUT_PAD:
            self._blackout(False)
            self._emit("pads")
            return
        if trigger_pad:
            self._trigger(False)
            self._emit("pads")
            return
        if event.bank == "A":
            self._bank_a(event.index)
        else:
            self._bank_b(event.index, held)
        self._emit("pads")

    def exit_progress(self):
        """0-1 while the exit chord is held, or None."""
        if self.exit_since is None:
            return None
        return min(1.0, (time.monotonic() - self.exit_since) / EXIT_HOLD_S)

    def exit_due(self):
        """True once the exit chord has been held long enough. The UI's tick polls this."""
        return self.exit_since is not None and self.exit_progress() >= 1.0

    def _strobe(self, on):
        """Pad A5 is a hold-to-strobe, live on every page and every effect. With strobe_sync set
        (room lighting on), the press goes there, so the ceiling and room strobe as one."""
        if self.strobe_sync is not None:
            self.strobe_sync("A5", on)
            return
        self.set_strobe(on)

    def strobe_bpm(self):
        rate = self.setting(RESERVED_KNOB, "global")
        return rate.value if rate is not None else None

    def set_strobe(self, on):
        """Ceiling strobe on or off, whoever asked."""
        if on == self.strobing:
            return
        self.strobing = on
        rate = self.setting(RESERVED_KNOB, "global")
        if self.link is not None:
            if on and rate is not None:
                self.link.set(rate.command, rate.value)
            self.link.set("strobe", 1 if on else 0)
        self.message = f"strobe {'on' if on else 'off'}"
        self._emit("pads")

    def _trigger(self, down, velocity=127):
        """Pad B8, for an effect with a trigger: press fires it, release lets go (holds matter)."""
        if down == self.triggering:
            return
        self.triggering = down
        if self.link is not None:
            self.link.trigger(down, max(0.0, min(1.0, velocity / 127.0)) if down else 0.0)
        self.message = f"{self.effect.trigger.lower()} {'on' if down else 'off'}" if self.effect.trigger else ""

    def _key(self, note):
        """A key chooses a palette: black keys multi-colour, white keys a colour family."""
        index = palette_for_note(note)
        if index is None:
            self.message = "key outside the palette keys (octave buttons back to 0?)"
            return
        self.choose_palette(index)

    def choose_palette(self, index):
        """Set the ceiling's palette, from a key or from the phone (Christmas has no key)."""
        palette = self.setting("palette", "global")
        if palette is None:
            return
        palette.value = palette.clamped(index)
        self._send(palette)
        self.message = f"palette: {palette.text()}"
        self._emit("knobs")

    def apply_report(self, name, value):
        """A value the ceiling changed by itself (e.g. a random palette on effect change)."""
        setting = next((s for s in self.sound + self.globals if s.command == name), None)
        if setting is None or setting.value == setting.clamped(value):
            return
        setting.value = setting.clamped(value)
        if name == "palette":
            self.message = f"palette: {setting.text()}"
        self._emit("knobs")
        self._emit("keys")

    def _bank_a(self, index):
        if index == NEXT_PAGE_PAD:
            if self.effect_pages() > 1:
                self.effect_page = (self.effect_page + 1) % self.effect_pages()
                self.message = f"effects {self.effect_page + 1}/{self.effect_pages()}"
                self._emit("page")
            return
        effect = self.effect_pads()[index]
        if effect is None:
            return
        if effect.index == self.effect_index:       # already running: just clear any preview
            self.armed_effect = None
            self._emit("preview")
            return
        if self.armed_effect is not None and self.armed_effect[0] == effect.index                 and self.arm_remaining() is not None:
            self.armed_effect = None                # second tap inside the window: go
            self.select_effect(effect.index)
            return
        self.armed_effect = (effect.index, time.monotonic())
        self.message = f"tap pad {index + 1} again for {effect.name}"
        self._emit("preview")

    def _bank_b(self, index, held):
        if index in TOGGLE_PADS:
            setting = self.toggle_pads()[TOGGLE_PADS.index(index)]
            if setting is None:
                return
            setting.value = 0.0 if setting.value >= 0.5 else 1.0
            self._send(setting)
            if setting.group == "effect":
                self.modified = True
            self.message = f"{setting.label}: {setting.text()}"
            self._emit("knobs")
        elif index in self.preset_pads():
            slot = self.preset_pads().index(index)
            self.save_preset(slot) if held >= HOLD_S else self.recall_preset(slot)
        elif index == KNOB_PAGE_PAD:
            if held >= HOLD_S:                      # hold: store the live state on the ceiling
                if self.link is not None:
                    self.link.save()
                self.message = "saved the live state to the ceiling"
                return
            self.page = PAGES[(PAGES.index(self.page) + 1) % len(PAGES)]
            self.knob_bank = 0
            self.toggle_page = 0
            self.message = f"knobs: {self.page}"
            self._emit("page")
        elif index == NEXT_PAGE_PAD:                # only reached when B8 is the paging pad
            if self.knob_banks() > 1:
                self.knob_bank = (self.knob_bank + 1) % self.knob_banks()
            if self.toggle_pages() > 1:
                self.toggle_page = (self.toggle_page + 1) % self.toggle_pages()
            self.message = f"{self.page} knobs {self.knob_bank + 1}/{self.knob_banks()}"
            self._emit("page")

    def _joystick(self, event):
        self.joy[event.direction] = event.amount
        if event.direction in ("left", "right"):
            if event.amount >= EFFECT_STEP and self._armed[event.direction]:
                self._armed[event.direction] = False
                self.select_effect(self.effect_index + (1 if event.direction == "right" else -1))
            elif event.amount <= REARM:
                self._armed[event.direction] = True
        else:
            brightness = self.setting("brightness", "global")
            if brightness is not None:
                if self._boost_base is None and event.amount > 0:
                    self._boost_base = brightness.value
                if event.amount > 0:
                    base = self._boost_base
                    target = base + (1.0 - base) * event.amount if event.direction == "up" \
                        else base * (1.0 - event.amount)
                    brightness.value = brightness.clamped(target)
                    self._send(brightness)
                elif self._boost_base is not None and self.joy["up"] == 0 and self.joy["down"] == 0:
                    brightness.value = self._boost_base
                    self._boost_base = None
                    self._send(brightness)
        self._emit("joystick")

    # -- actions ----------------------------------------------------------------------
    def select_effect(self, index):
        index = max(0, min(len(self.effects) - 1, index))
        if index == self.effect_index:
            return
        self.effect_index = index
        self.knob_bank = 0
        self.toggle_page = 0
        self.selected_knob = None
        self.modified = False
        self._load_preset_names()
        if self.link is not None:
            self.link.select_effect(index)
            for s in self.effect.settings:
                self.link.set(s.command, s.value)
        self.armed_effect = None
        self.message = f"effect: {self.effect.name}"
        self._emit("effect")
        self._emit("preview")

    def sync_from_device(self, snapshot):
        """Mirror what the ceiling is running, after connecting or reconnecting.

        The ceiling owns live state (PANEL_PLAN -> Who owns what): it keeps running while the
        panel is off and boots into its saved state, so the panel must adopt those values rather
        than push whatever it last had. Falls back to resync() for a device that can't answer.
        """
        if not snapshot or not snapshot.get("values"):
            self.resync()
            return
        info = snapshot.get("info", {})
        restarted = self.device_session is not None and info.get("session") != self.device_session
        self.device_session = info.get("session")

        stale = bool(self.catalog_hash and info.get("catalog") and info["catalog"] != self.catalog_hash)
        # Whoever has been running longer holds the state worth keeping: a panel that just started
        # adopts the running ceiling (no jolt on screen or on the lights), while a ceiling that
        # restarted mid-show is given back what the panel has been showing all along.
        device_uptime = float(info.get("uptime") or 0.0)
        panel_uptime = time.monotonic() - self.started_at
        if not stale and panel_uptime > device_uptime + RESTART_MARGIN_S:
            self.resync()
            self.message = (f"ceiling restarted - resent the panel's state "
                            f"(it was up {device_uptime:.0f}s, panel {panel_uptime:.0f}s)")
            self._emit("pads")
            return

        selected = snapshot.get("selected")
        if selected is not None and 0 <= selected < len(self.effects) and selected != self.effect_index:
            self.effect_index = selected           # no command back: this is where it already is
            self.knob_bank = self.toggle_page = 0
            self.selected_knob = None
            self.armed_effect = None
            self.modified = False
            self._load_preset_names()

        known = {s.command: s for s in self.effect.settings + self.sound + self.globals}
        applied = 0
        for command, value in snapshot["values"].items():
            setting = known.get(command)
            if setting is not None:
                setting.value = max(setting.min, min(setting.max, value))
                applied += 1
        self.strobing = bool(snapshot["values"].get("strobe", 0) >= 0.5)

        if stale:
            # Pads and knobs are built from the catalog; if it disagrees with the ceiling they
            # point at the wrong effects and parameters. Say so rather than misbehave quietly.
            self.message = "catalog is stale - regenerate it (gen_catalog.py) and restart"
        elif restarted:
            self.message = f"ceiling restarted - showing its state ({applied} settings)"
        else:
            self.message = f"mirroring the ceiling ({applied} settings)"
        for topic in ("effect", "preview", "pads", "knobs"):
            self._emit(topic)

    def resync(self):
        """Send everything: the selected effect, then every setting's current value.

        Called when a link comes back. Values changed while it was down would otherwise live only
        on the panel, and the screen would confidently show settings the ceiling never got.
        """
        if self.link is None:
            return
        colours = [s for s in self.globals if s.name in COLOR_SETTINGS]
        for setting in colours:
            self.link.set(setting.command, setting.value)
        self.link.select_effect(self.effect_index)
        for setting in self.effect.settings + self.sound + self.globals:
            if setting not in colours:
                self.link.set(setting.command, setting.value)
        self.message = "resent the settings after reconnecting"
        self._emit("pads")

    def select_knob(self, delta):
        """Keyboard fallback: move the arrow keys' target along the eight knobs."""
        count = len(self.page_settings())
        if not count:
            return
        current = 0 if self.selected_knob is None else self.selected_knob + delta
        self.selected_knob = current % count
        setting = self.page_settings()[self.selected_knob]
        self.message = f"K{self.selected_knob + 1} {setting.label} · {setting.text()}"
        self._emit("knobs")

    def set_page(self, page, bank=0):
        if page in PAGES:
            self.page = page
            self.toggle_page = 0
            self.knob_bank = min(bank, self.knob_banks() - 1)
            self._emit("page")

    def _blackout(self, on):
        """Pad A6 is a hold-to-blackout on every page. With blackout_sync set (room lighting on),
        the room lights go dark with the ceiling."""
        if self.blackout_sync is not None:
            self.blackout_sync("A6", on)
        else:
            self.set_blackout(on)

    def set_blackout(self, on):
        """Ceiling dark while a blackout is held, then straight back to its brightness. The
        brightness setting itself is never changed, so nothing can save a dark ceiling."""
        if on == self.blacked_out:
            return
        self.blacked_out = on
        brightness = self.setting("brightness", "global")
        if self.link is not None:
            self.link.set("brightness", 0 if on or brightness is None else brightness.value)
        self.message = f"blackout {'on' if on else 'off'}"
        self._emit("pads")

    def _send(self, setting):
        if self.blacked_out and setting.command == "brightness":
            return                              # it goes out when the blackout lets go
        if self.link is not None:
            self.link.set(setting.command, setting.value)

    # -- presets ----------------------------------------------------------------------
    def _preset_path(self, slot):
        return self.preset_dir / f"{_slug(self.effect.name)}__slot{slot + 1}.json"

    def _load_preset_names(self):
        self.preset_names = []
        for slot in range(PRESET_SLOTS):
            path = self._preset_path(slot)
            name = None
            if path.exists():
                try:
                    name = json.loads(path.read_text(encoding="utf-8")).get("name")
                except (OSError, json.JSONDecodeError):
                    name = "unreadable"
            self.preset_names.append(name)

    def save_preset(self, slot):
        self.preset_dir.mkdir(parents=True, exist_ok=True)
        name = f"{self.effect.name} {slot + 1}"
        data = dict(effect=self.effect.name, name=name,
                    params={s.name: round(s.value, 4) for s in self.effect.settings})
        self._preset_path(slot).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        self.preset_names[slot] = name
        self.modified = False
        self.message = f"saved preset {slot + 1}"
        self._emit("presets")

    def recall_preset(self, slot):
        path = self._preset_path(slot)
        if not path.exists():
            self.message = f"preset {slot + 1} is empty (hold to save)"
            self._emit("presets")
            return
        values = json.loads(path.read_text(encoding="utf-8")).get("params", {})
        for s in self.effect.settings:
            if s.name in values:
                s.value = s.clamped(float(values[s.name]))
                self._send(s)
        self.modified = False
        self.message = f"recalled preset {slot + 1}"
        self._emit("knobs")
        self._emit("presets")

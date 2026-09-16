"""Panel state: what the controller does, and what gets sent to the ceiling.

No Qt here. The UI subscribes with `listen()` and redraws what changed; the link receives
`set` commands. This module is the one the headless checks exercise.
"""

import json
import pathlib
import re
import time
from dataclasses import dataclass, field

from midi_in import Joy, Key, Knob, Pad

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG_PATH = ROOT / "Control" / "effect_catalog.json"
PRESET_DIR = ROOT / "Control" / "presets"

PAGES = ("effect", "sound", "global")

# Bank A is the effect list. Bank B is everything about the current page, at fixed positions so
# the pads mean the same thing whatever effect is selected:
TOGGLE_PADS = (0, 1, 2, 3)          # on/off settings of the current page (knobs suit these badly)
PRESET_PADS = (4, 5)                # tap to recall, hold to save
KNOB_PAGE_PAD = 6                   # cycles the knobs through effect / sound / global
NEXT_PAGE_PAD = 7                   # both banks: next page, when that bank has more than fits
PRESET_SLOTS = len(PRESET_PADS)
HOLD_S = 1.0                        # press longer than this to save instead of recall
EFFECT_STEP = 0.7                   # joystick push that counts as "next effect"
REARM = 0.1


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

    def __post_init__(self):
        if self.value is None:
            self.value = self.default

    @property
    def command(self):
        return f"fx.{self.name}" if self.group == "effect" else self.name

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
        if self.step == 1 and self.min == 0 and self.max == 1:
            return "on" if self.value >= 0.5 else "off"
        if self.step >= 1 and float(self.value).is_integer():
            return f"{int(self.value)}{' ' + self.unit if self.unit else ''}"
        return f"{self.value:.2f}{' ' + self.unit if self.unit else ''}"

    def fraction(self):
        span = self.max - self.min
        return 0.0 if span <= 0 else (self.value - self.min) / span


@dataclass
class Effect:
    index: int
    name: str
    description: str
    settings: list = field(default_factory=list)


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "effect"


class Model:
    def __init__(self, catalog_path=CATALOG_PATH, link=None, preset_dir=PRESET_DIR):
        catalog = json.loads(pathlib.Path(catalog_path).read_text(encoding="utf-8"))
        self.link = link
        self.preset_dir = pathlib.Path(preset_dir)
        self.effects = [
            Effect(e["index"], e["name"], e["description"],
                   [Setting(group="effect", **p) for p in e["params"]])
            for e in catalog["effects"]
        ]
        self.sound = [Setting(group="sound", **p) for p in catalog["sound_params"]]
        self.globals = [Setting(group="global", **p) for p in catalog["global_params"]]
        self.effect_index = 0
        self.page = "effect"
        self.knob_bank = 0              # which group of 8 knobs, for pages with many settings
        self.effect_page = 0            # bank A page, when there are more effects than pads
        self.toggle_page = 0            # bank B toggle page, when a page has more than four
        self.bank = "A"
        self.last_knob = None           # (index, time) for highlighting
        self.last_key = None            # (note, velocity, time)
        self.joy = {"left": 0.0, "right": 0.0, "up": 0.0, "down": 0.0}
        self.pads_down = set()
        self.preset_names = [None] * PRESET_SLOTS
        self.modified = False           # values changed since the preset was recalled
        self.message = ""               # one line of feedback for the status area
        self._armed = {"left": True, "right": True}
        self._pad_down_at = {}
        self._boost_base = None
        self._listeners = []
        self._load_preset_names()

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

    def knob_settings(self, page=None):
        """The continuous settings of a page: what the knobs control."""
        return [s for s in self.all_page_settings(page) if not s.is_toggle]

    def toggles(self, page=None):
        """The on/off settings of a page: what bank B's pads control."""
        return [s for s in self.all_page_settings(page) if s.is_toggle]

    def knob_banks(self, page=None):
        """How many groups of 8 knobs the page needs."""
        return max(1, -(-len(self.knob_settings(page)) // 8))

    def page_settings(self, page=None):
        settings = self.knob_settings(page)
        bank = self.knob_bank if page in (None, self.page) else 0
        bank = min(bank, self.knob_banks(page) - 1)
        return settings[bank * 8:(bank + 1) * 8]

    # -- what each pad means right now ---------------------------------------------
    def effect_pads(self):
        """Bank A: (effect or None) per pad, for the current effect page."""
        size = 8 if len(self.effects) <= 8 else NEXT_PAGE_PAD
        start = self.effect_page * size
        page = self.effects[start:start + size]
        return [page[i] if i < len(page) else None for i in range(size)] +                ([None] * (8 - size))

    def effect_pages(self):
        return max(1, -(-len(self.effects) // NEXT_PAGE_PAD)) if len(self.effects) > 8 else 1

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
        if isinstance(event, Knob):
            self._knob(event)
        elif isinstance(event, Pad):
            self._pad(event)
        elif isinstance(event, Joy):
            self._joystick(event)
        elif isinstance(event, Key):
            self.last_key = (event.note, event.velocity, time.monotonic()) if event.pressed else None
            self._emit("keys")

    def _knob(self, event):
        settings = self.page_settings()
        if event.index >= len(settings):
            return
        s = settings[event.index]
        new = s.clamped(s.value + event.delta * s.nudge)
        if new != s.value:
            s.value = new
            self._send(s)
            if s.group == "effect":
                self.modified = True
        self.last_knob = (event.index, time.monotonic())
        self._emit(f"knob:{event.index}")

    def _pad(self, event):
        self.bank = event.bank
        key = (event.bank, event.index)
        if event.pressed:
            self.pads_down.add(key)
            self._pad_down_at[key] = time.monotonic()
            self._emit("pads")
            return
        self.pads_down.discard(key)
        held = time.monotonic() - self._pad_down_at.get(key, time.monotonic())
        if event.bank == "A":
            self._bank_a(event.index)
        else:
            self._bank_b(event.index, held)
        self._emit("pads")

    def _bank_a(self, index):
        if index == NEXT_PAGE_PAD and self.effect_pages() > 1:
            self.effect_page = (self.effect_page + 1) % self.effect_pages()
            self.message = f"effects {self.effect_page + 1}/{self.effect_pages()}"
            self._emit("page")
            return
        effect = self.effect_pads()[index]
        if effect is not None:
            self.select_effect(effect.index)

    def _bank_b(self, index, held):
        if index in TOGGLE_PADS:
            setting = self.toggle_pads()[TOGGLE_PADS.index(index)]
            if setting is None:
                return
            setting.value = 0.0 if setting.value >= 0.5 else 1.0
            self._send(setting)
            if setting.group == "effect":
                self.modified = True
            self.message = f"{setting.name}: {setting.text()}"
            self._emit("knobs")
        elif index in PRESET_PADS:
            slot = PRESET_PADS.index(index)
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
        elif index == NEXT_PAGE_PAD:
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
        self.modified = False
        self._load_preset_names()
        if self.link is not None:
            self.link.select_effect(index)
            for s in self.effect.settings:
                self.link.set(s.command, s.value)
        self.message = f"effect: {self.effect.name}"
        self._emit("effect")

    def set_page(self, page, bank=0):
        if page in PAGES:
            self.page = page
            self.toggle_page = 0
            self.knob_bank = min(bank, self.knob_banks() - 1)
            self._emit("page")

    def _send(self, setting):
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

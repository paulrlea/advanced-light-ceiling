"""MPK mini controller input: raw MIDI in, panel events out.

The decoder is pure (messages in, events out) so it can be tested against recorded captures with
no controller attached; see panel_check.py. MidiInput adds the port and a reader thread.
"""

import json
import pathlib
import threading
import time
from dataclasses import dataclass

MAP_PATH = pathlib.Path(__file__).resolve().parent / "mpk_map.json"


@dataclass
class Knob:
    index: int          # 0-7
    delta: int          # detents, signed


@dataclass
class Pad:
    bank: str           # "A" or "B"
    index: int          # 0-7
    pressed: bool
    velocity: int = 0   # 0-127; 0 for program-change mode, which has no release


@dataclass
class Key:
    note: int
    pressed: bool
    velocity: int = 0


@dataclass
class Joy:
    direction: str      # "left", "right", "up", "down"
    amount: float       # 0-1 after the dead zone; 0 means released


@dataclass
class Wheel:
    axis: str           # pitch (-1..1), modulation (0..1)
    value: float


@dataclass
class Disconnected:
    pass


def load_map(path=MAP_PATH):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


CONTROLLER_PRESETS = ("mk3", "mk4")


def load_preset(name="mk3"):
    if name not in CONTROLLER_PRESETS:
        raise ValueError(f"Unknown controller preset: {name}")
    return load_map(MAP_PATH if name == "mk3" else MAP_PATH.with_name("mpk_mini_iv.json"))


class Decoder:
    """Turns mido messages into panel events, following the mapping file."""

    def __init__(self, mapping=None):
        m = mapping or load_map()
        self.map = m
        self.knob_cc = {cc: i for i, cc in enumerate(m["knob_ccs"])}
        self.pad_by_number = {}
        for bank, numbers in m["pads"].items():
            for i, number in enumerate(numbers):
                self.pad_by_number[number] = (bank, i)
        self.joy_cc = {cc: name for name, cc in m["joystick_ccs"].items()}
        self.deadzone = m.get("joystick_deadzone", 32)
        self.controls_channel = m["controls_channel"]
        self.pad_channel = m["pad_channel"]
        self._joy_active = {}       # direction -> last amount, to suppress spring-back blips
        self.last_bank = "A"

    def decode(self, msg):
        """Returns a list of events (usually 0 or 1)."""
        kind = msg.type
        channel = getattr(msg, "channel", None)

        if channel == self.pad_channel:
            return self._pad(msg, kind)
        if channel == self.controls_channel:
            if self.map.get("wheel_controls"):
                if kind == "pitchwheel":
                    return [Wheel("pitch", msg.pitch / (8191 if msg.pitch > 0 else 8192))]
                wheels = self.map["wheel_controls"]
                if kind == "control_change" and msg.control == wheels.get("modulation_cc", wheels.get("effect_cc", 1)):
                    return [Wheel("modulation", msg.value / 127)]
            if kind == "control_change":
                if msg.control in self.knob_cc:
                    return self._knob(msg)
                if msg.control in self.joy_cc:
                    return self._joy(msg)
                return []
            if kind in ("note_on", "note_off"):
                pressed = kind == "note_on" and msg.velocity > 0
                return [Key(msg.note, pressed, msg.velocity if pressed else 0)]
        return []

    def _knob(self, msg):
        index = self.knob_cc[msg.control]
        value = msg.value
        if self.map.get("knob_mode", "relative") != "relative":
            return []                                  # absolute mode needs its own handling
        if value == 0 or value == 64:
            return []
        delta = value if value < 64 else value - 128
        return [Knob(index, delta)]

    def _pad(self, msg, kind):
        number = None
        pressed = True
        velocity = 0
        if kind in ("note_on", "note_off"):
            number = msg.note
            pressed = kind == "note_on" and msg.velocity > 0
            velocity = msg.velocity if pressed else 0
        elif kind == "control_change":                  # pads in CC mode
            number = msg.control
            pressed = msg.value > 0
            velocity = msg.value
        elif kind == "program_change":                  # pads in PROG mode: press only
            number = msg.program
        else:
            return []                                   # aftertouch and anything else: ignored
        if number not in self.pad_by_number:
            return []
        bank, index = self.pad_by_number[number]
        self.last_bank = bank
        events = [Pad(bank, index, pressed, velocity)]
        if kind == "program_change":
            events.append(Pad(bank, index, False, 0))   # synthesize the missing release
        return events

    def _joy(self, msg):
        direction = self.joy_cc[msg.control]
        amount = 0.0
        if msg.value >= self.deadzone:
            amount = (msg.value - self.deadzone) / (127.0 - self.deadzone)
        opposite = {"left": "right", "right": "left", "up": "down", "down": "up"}[direction]
        if amount > 0 and self._joy_active.get(opposite, 0) > amount:
            return []                                   # spring-back blip on the other direction
        if amount == 0 and self._joy_active.get(direction, 0) == 0:
            return []                                   # already released
        self._joy_active[direction] = amount
        return [Joy(direction, amount)]


RETRY_S = 2.0


class MidiInput:
    """Opens the controller and calls `on_event` from a reader thread.

    Keeps trying: the panel starts without the MPK attached, and picks it up whenever it is
    plugged in (or replugged). A dead reader thread used to look like a dead panel.
    """

    def __init__(self, on_event, mapping=None, port_name=None, on_log=None):
        self.on_event = on_event
        self.decoder = Decoder(mapping)
        self.port_name = port_name
        self.port = None
        self.error = None
        self.messages = 0
        self.last_event_at = None
        self.log = on_log or (lambda _text: None)
        self._thread = None
        self._stop = threading.Event()

    @staticmethod
    def find_port(substring):
        import mido
        return next((n for n in mido.get_input_names() if substring in n), None)

    def start(self):
        """Starts the reader thread. Returns whether the controller was there right away; the
        thread keeps looking either way."""
        self._thread = threading.Thread(target=self._run, daemon=True, name="midi-in")
        self._thread.start()
        for _ in range(20):                              # give the first open a moment to report
            if self.port is not None or self.error is not None:
                break
            time.sleep(0.05)
        return self.port is not None

    def _open(self):
        import mido
        names = mido.get_input_names()
        if self.port_name:
            name = next((n for n in names if n == self.port_name), None)
        else:
            wanted = self.decoder.map["device_substring"].casefold()
            excluded = self.decoder.map.get("exclude_port_substrings", [])
            name = next((n for n in names if wanted in n.casefold()
                         and not any(s.casefold() in n.casefold() for s in excluded)), None)
        if name is None:
            self.error = "controller not found"
            return False
        try:
            self.port = mido.open_input(name)
        except OSError as e:                             # busy (another app holds it on Windows)
            self.error = str(e)
            return False
        self.error = None
        self.open_name = name
        self.decoder = Decoder(self.decoder.map)  # clear wheel arming after reconnect
        self.log(f"controller opened: {name}")
        return True

    def _run(self):
        while not self._stop.is_set():
            if self.port is None and not self._open():
                self._stop.wait(RETRY_S)
                continue
            try:
                for msg in self.port:                    # blocks until the port closes
                    if self._stop.is_set():
                        return
                    self.messages += 1
                    self.last_event_at = time.monotonic()
                    for event in self.decoder.decode(msg):
                        self.on_event(event)
            except (OSError, ValueError) as e:           # unplugged mid-stream
                self.error = str(e)
            if self._stop.is_set():
                return
            self.log(f"controller lost: {self.error or 'port closed'}")
            self.on_event(Disconnected())
            try:
                self.port.close()
            except (OSError, ValueError):
                pass
            self.port = None
            self._stop.wait(RETRY_S)

    def close(self):
        self._stop.set()
        if self.port is not None:
            try:
                self.port.close()
            except (OSError, ValueError):
                pass

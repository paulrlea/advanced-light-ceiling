"""Splits the MPK between the ceiling and the room.

- Bank A, knobs, joystick and keys: the ceiling (model.apply), as before.
- Bank B and the wheels: the room (Room.apply), always live: no mode to switch into.
- Hold pad A8 ("More") for HOLD_S: until it is released, Bank B goes to the ceiling instead,
  for its toggles, presets, knob paging and effect trigger. A plain tap on A8 still pages
  effects, delivered on release.

A pad's release always goes to whoever got its press, so a hold can never get stuck.
"""
import time

from midi_in import Pad, Wheel, Disconnected

MORE = ("A", 7)
HOLD_S = 1.0


class PartyRouter:
    def __init__(self, ceiling, room=None, clock=time.monotonic, on_change=lambda: None):
        self.ceiling = ceiling
        self.room = room            # None when the panel runs without DMX
        self.clock = clock
        self.on_change = on_change
        self.owners = {}
        self.more_down_at = None
        self.more_press = None
        self.extras = False         # Bank B drives the ceiling while A8 is held

    def tick(self):
        """Call a few times a second: turns a long A8 press into the extras hold."""
        if (self.more_down_at is not None and not self.extras
                and self.clock() - self.more_down_at >= HOLD_S):
            self.extras = True
            self.on_change()

    def send(self, event):
        if isinstance(event, Disconnected):
            self.owners.clear()
            self.more_down_at = self.more_press = None
            if self.extras:
                self.extras = False
                self.on_change()
            if self.room is not None:
                self.room(event)
            self.ceiling(event)
            return
        if isinstance(event, Wheel):
            (self.room or self.ceiling)(event)
            return
        if not isinstance(event, Pad):
            self.ceiling(event)
            return
        key = (event.bank, event.index)
        if key == MORE and self.room is not None:
            self._more(event)
            return
        if event.pressed:
            owner = self.ceiling
            if event.bank == "B" and self.room is not None and not self.extras:
                owner = self.room
            self.owners[key] = owner
            owner(event)
        else:
            owner = self.owners.pop(key, None)
            if owner is not None:
                owner(event)
            elif event.velocity == 0 and event.bank == "B" and self.room is not None and not self.extras:
                self.room(event)    # program-change pads send no press/release pairs

    def _more(self, event):
        self.tick()
        if event.pressed:
            self.more_down_at = self.clock()
            self.more_press = event
            return
        held = self.extras
        press, self.more_down_at, self.more_press = self.more_press, None, None
        if held:
            self.extras = False
            self.on_change()
        elif press is not None:
            self.ceiling(press)     # a tap: page effects as before
            self.ceiling(event)


class HoldSync:
    """One control for the whole room: any of its sources turns it on for the ceiling and the
    room lights together, and it stops when the last of them lets go."""

    def __init__(self, apply):
        import threading
        self.apply = apply          # callable(on)
        self.holders = set()
        self.lock = threading.Lock()

    def set(self, source, down):
        with self.lock:
            was = bool(self.holders)
            (self.holders.add if down else self.holders.discard)(source)
            now = bool(self.holders)
        if now != was:
            self.apply(now)


class StrobeSync(HoldSync):
    """Pad A5 (the ceiling's), pad B6 (the room's) and the phone's Strobe all strobe the ceiling
    and the room lights together, at the ceiling's strobe rate (K1)."""

    def __init__(self, model, room):
        self.model, self.room = model, room
        super().__init__(self._apply)
        model.strobe_sync = self.set
        room.strobe_sync = self.set

    def _apply(self, on):
        self.room.set_strobe(on, self.model.strobe_bpm())
        self.model.set_strobe(on)


class BlackoutSync(HoldSync):
    """Pads A6 and B7 and the phone's Blackout darken the ceiling and the room lights together."""

    def __init__(self, model, room):
        self.model, self.room = model, room
        super().__init__(self._apply)
        model.blackout_sync = self.set
        room.blackout_sync = self.set

    def _apply(self, on):
        self.room.set_blackout(on)
        self.model.set_blackout(on)

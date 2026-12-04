"""Ceiling/DMX routing, with a B7+B8 mode chord and release ownership."""
from midi_in import Pad, Wheel, Joy, Disconnected


class ModeRouter:
    def __init__(self, is_room, toggle, ceiling, room, available=lambda: True):
        self.is_room, self.toggle = is_room, toggle
        self.ceiling, self.room = ceiling, room
        self.held = set()
        self.owners = {}
        self.pending = {}
        self.chord = False
        self.pitch = 0.0
        self.available = available
        self.last_mode = is_room()
        self.block_pitch = False
        self.block_effect = False
        self.has_wheels = False

    def send(self, event):
        if not self.available():
            self.ceiling(event)
            return
        mode = self.is_room()
        if mode != self.last_mode:
            self.block_pitch = abs(self.pitch) > 0.0625
            self.block_effect = self.has_wheels
            self.last_mode = mode
        if isinstance(event, Wheel):
            self.has_wheels = True
        if isinstance(event, Wheel) and event.axis == "pitch":
            self.pitch = event.value
            if self.block_pitch:
                if abs(event.value) <= 0.0625:
                    self.block_pitch = False
                else:
                    return
        if isinstance(event, Wheel) and event.axis == "modulation":
            if 48/127 <= event.value <= 79/127:
                self.block_effect = False
        if isinstance(event, Joy):
            if event.direction in ("up", "down") and self.block_pitch:
                return
            if event.direction in ("left", "right") and self.block_effect:
                return
        if isinstance(event, Disconnected):
            self.room(event)
            self.ceiling(event)
            self.pitch = 0.0
            # Cancel holds, never synthesize releases that can save/recall presets.
            self.held.clear()
            self.pending.clear()
            self.owners.clear()
            self.chord = False
            self.block_pitch = self.block_effect = False
            return
        if isinstance(event, Pad):
            key = (event.bank, event.index)
            chord_keys = {("B", 6), ("B", 7)}
            if event.pressed:
                self.held.add(key)
                if key in chord_keys:
                    self.pending[key] = event
                    if self.held == chord_keys and abs(self.pitch) <= 0.0625:
                        self.chord = True
                        self.pending.clear()
                        self.toggle()
                    return
                owner = self.room if self.is_room() else self.ceiling
                self.owners[key] = owner
                owner(event)
                return
            self.held.discard(key)
            if key in chord_keys and self.chord:
                if not self.held.intersection(chord_keys):
                    self.chord = False
                return
            if key in self.pending:
                press = self.pending.pop(key)
                owner = self.room if self.is_room() else self.ceiling
                owner(press)
                owner(event)
                return
            owner = self.owners.pop(key, None)
            if owner:
                owner(event)
            return
        (self.room if self.is_room() else self.ceiling)(event)

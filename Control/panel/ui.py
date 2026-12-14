"""The panel screen.

Implements Control/design/panel_implementation.md (artboards 2a / 2b): a status strip, both pad
banks with their captions, eight knob cells, the effect line, the key strip, a message lane and the
joystick row. With room lighting on, Bank B shows the room looks, the bottom left shows the room
(RoomStatus) and the bottom right every fixture's live colour (FixturePanel). Flat fills, no radii,
no animation.

Everything scales from one factor, s = height / 720. Repaints stay per widget: the dirty set is
flushed at REPAINT_HZ, so a knob spin repaints one 181x168 cell (see PANEL_PLAN.md).
"""

import time

from PySide6 import QtCore, QtGui, QtWidgets

import model as model_mod
from model import PAGES

BASE_H = 720.0
BASE_W = 1280.0
REPAINT_HZ = 30
HIGHLIGHT_S = 1.2           # how long a just-turned knob stays hot
MESSAGE_S = 3.0             # how long a message holds before the lane goes dormant

C = {  # design tokens, panel_implementation.md section 1
    "BG": "#161413", "CELL": "#232120", "CELL_HOT": "#2A2523", "RULE": "#37332F",
    "RULE_IN": "#2A2725", "TRACK": "#33302E", "RING": "#CFCAC7", "INK": "#F8F4F4",
    "DIM": "#9B9797", "DESC": "#8A8683", "EMPTY": "#807C7A", "A_RED": "#FF563C",
    "B_GREEN": "#78DC8C", "RESERVED": "#FFB042", "BAD": "#F06464",
    "RESERVED_FILL": "#241F1A", "STROBE_CELL": "#1D1917", "DISPLAY_OFF": "#1F1D1C",
}
COLOR = {name: QtGui.QColor(value) for name, value in C.items()}

_scale = {"s": 1.0}         # set by PanelWindow.resizeEvent; read by every painter


def s(value=1.0):
    return value * _scale["s"]


def blend(front, back, amount):
    """Flat mix, because the spec forbids alpha."""
    f, b = QtGui.QColor(front), QtGui.QColor(back)
    return QtGui.QColor(int(b.red() + (f.red() - b.red()) * amount),
                        int(b.green() + (f.green() - b.green()) * amount),
                        int(b.blue() + (f.blue() - b.blue()) * amount))


_family = None


def family():
    global _family
    if _family is None:
        have = set(QtGui.QFontDatabase.families())
        _family = next((f for f in ("Archivo", "DejaVu Sans", "Segoe UI") if f in have), "")
    return _family


def font(px, weight=400, tracking=0.0):
    f = QtGui.QFont(family())
    f.setPixelSize(max(10, int(round(s(px)))))
    f.setWeight(QtGui.QFont.Weight(min(900, max(100, int(weight)))))
    if tracking:
        f.setLetterSpacing(QtGui.QFont.SpacingType.PercentageSpacing, 100 + tracking * 100)
    return f


def text(p, rect, string, colour, fnt, align=QtCore.Qt.AlignmentFlag.AlignLeft |
         QtCore.Qt.AlignmentFlag.AlignVCenter, elide=True):
    p.setFont(fnt)
    p.setPen(COLOR[colour] if isinstance(colour, str) else colour)
    if elide:
        string = QtGui.QFontMetrics(fnt).elidedText(
            string, QtCore.Qt.TextElideMode.ElideRight, int(rect.width()))
    p.drawText(rect, int(align), string)


def text_fit(p, rect, string, colour, px, weight=400, tracking=0.0, floor=0.72, **kw):
    """Shrink a label to fit before eliding it. The design is drawn in Archivo; Debian ships
    DejaVu Sans, whose wider metrics would otherwise clip pad labels and knob names."""
    size = px
    while size > px * floor:
        if QtGui.QFontMetrics(font(size, weight, tracking)).horizontalAdvance(string)                 <= rect.width():
            break
        size -= 0.5
    text(p, rect, string, colour, font(size, weight, tracking), **kw)


# Type sizes shared by every cell of a kind, so the eight knobs (and the sixteen pads) always agree.
# PanelWindow._refit picks each one as the largest size at which *every* current label fits, so
# the text grows into whatever room the screen has instead of each cell shrinking on its own.
_fit = {"knob_name": 12.5, "knob_name_lines": 1, "knob_desc": 11.0, "pad_label": 14.5}


def wrapped_height(string, px, weight, width):
    """Height of `string` word-wrapped into `width`, or None if one word alone is wider."""
    metrics = QtGui.QFontMetrics(font(px, weight))
    if any(metrics.horizontalAdvance(word) > width for word in string.split()):
        return None
    return metrics.boundingRect(QtCore.QRect(0, 0, max(1, int(width)), 100000),
                                int(QtCore.Qt.TextFlag.TextWordWrap), string).height()


def line_height(px, weight):
    return QtGui.QFontMetrics(font(px, weight)).lineSpacing()


def largest_size(texts, base, top, weight, width, height=None, max_lines=None):
    """The largest size in [0.75 x base, top], in 720p pixels, at which every text wraps into
    `width` within `height` pixels and/or `max_lines` lines."""
    size = top
    while size > base * 0.75:
        room = height if height is not None else float("inf")
        if max_lines is not None:
            room = min(room, max_lines * line_height(size, weight) + 1)
        if all((h := wrapped_height(t, size, weight, width)) is not None and h <= room
               for t in texts):
            return size
        size -= 0.5
    return base * 0.75


def fill(p, rect, colour):
    p.fillRect(rect, COLOR[colour] if isinstance(colour, str) else colour)


class Bridge(QtCore.QObject):
    """Carries model notifications from the MIDI thread to the Qt thread."""
    changed = QtCore.Signal(str)


class Section(QtWidgets.QWidget):
    """Base: knows the model and paints the window ground."""

    def __init__(self, model):
        super().__init__()
        self.model = model
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def ground(self, p):
        fill(p, self.rect(), "BG")


class Pulse(QtWidgets.QWidget):
    """A dot that blinks once a second, driven by the Qt event loop.

    With linuxfb, a panel that has died leaves its last frame on the screen, so a dead panel and
    a live one look identical. If this dot is still blinking, the event loop is running.
    """

    def __init__(self):
        super().__init__()
        self.on = True
        timer = QtCore.QTimer(self)
        timer.timeout.connect(self._beat)
        timer.start(1000)

    def _beat(self):
        self.on = not self.on
        self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        fill(p, self.rect(), "BG")
        size = min(self.width(), self.height()) * 0.5
        dot = QtCore.QRectF((self.width() - size) / 2, (self.height() - size) / 2, size, size)
        fill(p, dot, "DIM" if self.on else "RULE")


class StatusStrip(Section):
    """Link and controller state, and which knob page is selected."""

    def __init__(self, model, link, midi_status):
        super().__init__(model)
        self.link = link
        self.midi_status = midi_status

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.ground(p)
        h = self.height()
        x = s(18)                                   # the liveness dot sits in the first 16 px
        ok_link = getattr(self.link, "connected", False)
        link_state = "B_GREEN" if ok_link and self.link.name != "none" else (
            "RESERVED" if ok_link else "BAD")
        midi_ok, midi_text = self.midi_status()
        for caption, value, state in (
                ("CEILING", getattr(self.link, "status", "unknown"), link_state),
                ("CONTROL", midi_text.split(":")[0] if midi_ok else midi_text,
                 "B_GREEN" if midi_ok else "BAD")):
            square = QtCore.QRectF(x, (h - s(8)) / 2, s(8), s(8))
            fill(p, square, state)
            x += s(14)
            cap_font = font(10.5, 600, 0.12)
            w = QtGui.QFontMetrics(cap_font).horizontalAdvance(caption) + s(8)
            text(p, QtCore.QRectF(x, 0, w, h), caption, "DIM", cap_font)
            x += w
            val_font = font(12, 700)
            room = max(s(80), self.width() * 0.44 - x)
            w = min(room, QtGui.QFontMetrics(val_font).horizontalAdvance(value.upper()) + s(24))
            text_fit(p, QtCore.QRectF(x, 0, w, h), value.upper(), "INK", 12, 700)
            x += w

        seg_font = font(11, 700, 0.1)
        right = self.width() - s(16)
        for page in reversed(PAGES):
            label = page.upper()
            w = QtGui.QFontMetrics(seg_font).horizontalAdvance(label) + s(18)
            rect = QtCore.QRectF(right - w, (h - s(20)) / 2, w, s(20))
            current = page == self.model.page
            fill(p, rect, "A_RED" if current else "CELL")
            text(p, rect, label, "BG" if current else "DIM",
                 font(11, 800 if current else 600, 0.1),
                 QtCore.Qt.AlignmentFlag.AlignCenter)
            right -= w + s(2)
        fill(p, QtCore.QRectF(0, h - s(2), self.width(), s(2)), "RULE")


class BankCaption(Section):
    """`BANK A · EFFECTS` plus the 2 px identity rule under it."""

    def __init__(self, model, bank, name, hint):
        super().__init__(model)
        self.bank, self.name, self.hint = bank, name, hint
        self.colour = "A_RED" if bank == "A" else "B_GREEN"

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.ground(p)
        h = self.height()
        cap = font(12.5, 800, 0.16)
        x = s(16)
        w = QtGui.QFontMetrics(cap).horizontalAdvance(self.name) + s(10)
        text(p, QtCore.QRectF(x, 0, w, h - s(4)), self.name, self.colour, cap)
        hint = self.hint() if callable(self.hint) else self.hint
        text(p, QtCore.QRectF(x + w, 0, self.width() - x - w - s(16), h - s(4)),
             hint, "DIM", font(11, 600, 0.12))
        fill(p, QtCore.QRectF(s(16), h - s(4), self.width() - s(32), s(2)), self.colour)


PAD_NUMBER_H = 14       # pad number row, 720p pixels
PAD_STATE_H = 14        # state line (ON, EMPTY, HOLD · 128)
KNOB_PAD = 12
KNOB_RING = 44


def paint_pad(p, rect, number, label, state, kind, down=False):
    """One pad, shared by the ceiling and room pages. kind: empty, idle, selected, on,
    reserved or armed."""
    look = {
        "empty":    ("BG", "RULE_IN", "EMPTY", "EMPTY", "EMPTY"),
        "idle":     ("CELL", "TRACK", "DIM", "INK", "DIM"),
        "selected": ("A_RED", "A_RED", None, "BG", None),
        "on":       ("B_GREEN", "B_GREEN", None, "BG", None),
        "reserved": ("RESERVED_FILL", "RESERVED", "RESERVED", "INK", "RESERVED"),
        "armed":    ("CELL_HOT", "A_RED", "A_RED", "INK", "A_RED"),
    }[kind]
    bg, border, num_c, label_c, state_c = look
    fill(p, rect, bg)
    if num_c is None:                       # filled pads: numbers and state blend into the fill
        num_c = blend(COLOR["BG"], COLOR[bg], 0.65)
        state_c = blend(COLOR["BG"], COLOR[bg], 0.8)
    pen = QtGui.QPen(COLOR[border], s(2) * (2 if down else 1))
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.MiterJoin)
    p.setPen(pen)
    p.drawRect(rect.adjusted(s(1), s(1), -s(1), -s(1)))
    inner = rect.adjusted(s(9), s(6), -s(9), -s(6))
    text(p, QtCore.QRectF(inner.x(), inner.y(), inner.width(), s(13)), number,
         num_c, font(10, 700, 0.1))
    state_h = s(PAD_STATE_H)
    if state:
        text_fit(p, QtCore.QRectF(inner.x(), inner.bottom() - state_h, inner.width(), state_h),
                 state, state_c, 11, 700, 0.08, floor=0.8)
    # The label wraps onto a second line at the size every pad shares (_fit), bottom-aligned
    # just above the state line so labels of one and two lines sit on the same baseline.
    label = label or "—"
    px = _fit["pad_label"]
    area = QtCore.QRectF(inner.x(), inner.y() + s(PAD_NUMBER_H), inner.width(),
                         inner.height() - s(PAD_NUMBER_H) - state_h)
    if wrapped_height(label, px, 700, area.width()) is None:
        text_fit(p, QtCore.QRectF(area.x(), area.bottom() - s(20), area.width(), s(20)),
                 label, label_c, px, 700)       # one unbreakable word: shrink it instead
        return
    p.setFont(font(px, 700))
    p.setPen(COLOR[label_c] if isinstance(label_c, str) else label_c)
    p.drawText(area, int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignBottom
                         | QtCore.Qt.TextFlag.TextWordWrap), label)


class PadGrid(Section):
    """Eight pads, hardware order: 5-8 on the top row, 1-4 below."""

    def __init__(self, model, bank, labeller):
        super().__init__(model)
        self.bank = bank
        self.labeller = labeller

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.ground(p)
        gap = s(5)
        left, right = s(16), self.width() - s(16)
        cw = (right - left - 3 * gap) / 4
        ch = (self.height() - gap) / 2
        for slot in range(8):
            row = 0 if slot >= 4 else 1
            rect = QtCore.QRectF(left + (slot % 4) * (cw + gap), row * (ch + gap), cw, ch)
            self._pad(p, rect, slot, *self.labeller(self.bank, slot))

    def _pad(self, p, rect, slot, label, state, kind):
        paint_pad(p, rect, str(slot + 1), label, state, kind, (self.bank, slot) in self.model.pads_down)


def paint_knob(p, rect, tag, name, fraction, number, unit, desc, hot=False, reserved=False,
               selected=False):
    """One knob cell, shared by the ceiling and room pages: tag, name, ring, value, unit and
    description. name None draws an unassigned cell."""
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    fill(p, rect, "STROBE_CELL" if reserved else ("CELL_HOT" if hot else "BG"))
    fill(p, QtCore.QRectF(rect.right() - s(2), rect.y(), s(2), rect.height()), "RULE_IN")
    fill(p, QtCore.QRectF(rect.x(), rect.bottom() - s(2), rect.width(), s(2)), "RULE_IN")
    if selected:                            # keyboard fallback: the arrows drive this one
        p.setPen(QtGui.QPen(COLOR["DIM"], s(2)))
        p.drawRect(rect.adjusted(s(1), s(1), -s(3), -s(3)))
    x0, y0 = rect.x(), rect.y()
    pad = s(KNOB_PAD)
    inner_w = rect.width() - 2 * pad - s(2)
    tag_font = font(10, 700, 0.12)
    tag_w = QtGui.QFontMetrics(tag_font).horizontalAdvance("K8") + s(8)
    name_px, name_lines = _fit["knob_name"], _fit["knob_name_lines"]
    name_lh = line_height(name_px, 600)
    text(p, QtCore.QRectF(x0 + pad, y0 + pad, tag_w, name_lh), tag, "DIM", tag_font)
    name_rect = QtCore.QRectF(x0 + pad + tag_w, y0 + pad, inner_w - tag_w, name_lh * name_lines)
    p.setFont(font(name_px, 600))
    p.setPen(COLOR["RESERVED" if reserved else "INK"] if name else COLOR["EMPTY"])
    p.drawText(name_rect, int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop
                              | QtCore.Qt.TextFlag.TextWordWrap), name or "—")

    # Every cell reserves the same name height, so rings and values line up across the grid.
    ring_colour = "RESERVED" if reserved else ("A_RED" if hot else "RING")
    ring = QtCore.QRectF(x0 + pad, name_rect.bottom() + s(8), s(KNOB_RING), s(KNOB_RING))
    p.setPen(QtGui.QPen(COLOR["TRACK"], s(4.5), c=QtCore.Qt.PenCapStyle.FlatCap))
    p.drawArc(ring, 0, 360 * 16)
    if name and fraction > 0:
        p.setPen(QtGui.QPen(COLOR[ring_colour], s(4.5), c=QtCore.Qt.PenCapStyle.FlatCap))
        p.drawArc(ring, 90 * 16, -int(360 * 16 * min(1.0, fraction)))

    value_x = ring.right() + s(11)
    value_rect = QtCore.QRectF(value_x, ring.y(), rect.right() - value_x - pad, s(32))
    if not name:
        text(p, value_rect, "—", "EMPTY", font(28, 800))
        return
    text_fit(p, value_rect, number, "A_RED" if hot else "INK", 28, 800, floor=0.5)
    if unit:
        text(p, QtCore.QRectF(value_x, ring.y() + s(30), value_rect.width(), s(13)),
             unit, "RESERVED" if reserved else "DIM", font(10.5, 600, 0.1))
    desc_rect = QtCore.QRectF(x0 + pad, ring.bottom() + s(10), inner_w,
                              rect.bottom() - ring.bottom() - s(12))
    p.setFont(font(_fit["knob_desc"], 400))
    p.setPen(COLOR["DESC"])
    p.drawText(desc_rect, int(QtCore.Qt.AlignmentFlag.AlignTop |
                              QtCore.Qt.TextFlag.TextWordWrap), desc or "")


class KnobCell(Section):
    """One knob: ring, value, unit, name and description."""

    def __init__(self, model, index):
        super().__init__(model)
        self.index = index

    def paintEvent(self, _):
        m = self.model
        p = QtGui.QPainter(self)
        settings = m.page_settings()
        setting = settings[self.index] if self.index < len(settings) else None
        reserved = setting is not None and setting.name == model_mod.RESERVED_KNOB
        hot = bool(m.last_knob and m.last_knob[0] == self.index
                   and time.monotonic() - m.last_knob[1] < HIGHLIGHT_S)
        number, unit = self._split(setting) if setting else ("", "")
        paint_knob(p, QtCore.QRectF(self.rect()), f"K{self.index + 1}",
                   setting.label if setting else None,
                   setting.fraction() if setting else 0, number, unit,
                   self.describe(setting) if setting else "", hot, reserved,
                   m.selected_knob == self.index)

    @staticmethod
    def describe(setting):
        if setting.name == model_mod.RESERVED_KNOB:
            return "Manual strobe rate. K1 is reserved on every page."
        return setting.description

    @staticmethod
    def _split(setting):
        """Number on the value line, unit on the line below."""
        if setting.is_toggle:
            return ("ON" if setting.value >= 0.5 else "OFF"), ""
        if setting.step >= 1 and float(setting.value).is_integer():
            return f"{int(setting.value)}", setting.display_unit
        return f"{setting.value:.2f}", setting.display_unit


class RoomStatus(Section):
    """Bottom left: the room lighting at a glance. The look in big type, brightness, what is
    held, the adapter, and how to reach the phone page. Replaces the kick counter."""

    def __init__(self, model, live):
        super().__init__(model)
        self.live = live
        self.room = None
        self.host = "lightceiling.local:8080"

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.ground(p)
        x0, w = s(16), self.width() - s(32)
        y = s(4)
        cap = font(12.5, 800, 0.16)
        cw = QtGui.QFontMetrics(cap).horizontalAdvance("ROOM") + s(10)
        text(p, QtCore.QRectF(x0, y, cw, s(20)), "ROOM", "B_GREEN", cap)
        room = self.room
        if room is None:
            text(p, QtCore.QRectF(x0 + cw, y, w - cw, s(20)),
                 "LIGHTING OFF · START THE PANEL WITH --DMX", "DIM", font(11, 600, 0.12))
            fill(p, QtCore.QRectF(x0, y + s(22), w, s(2)), "B_GREEN")
            return
        snap = room.snapshot()
        if snap["error"]:
            state, status = "BAD", snap["error"]
        elif snap["backend"] == "preview":
            state, status = "RESERVED", "PREVIEW · NO DMX HARDWARE"
        elif snap["connected"]:
            state, status = "B_GREEN", "DMX OUT · " + (snap["status"] or "LIVE")
        else:
            state, status = "BAD", snap["status"] or "DMX ADAPTER NOT FOUND"
        fill(p, QtCore.QRectF(x0 + cw, y + s(6), s(8), s(8)), state)
        text_fit(p, QtCore.QRectF(x0 + cw + s(14), y, w - cw - s(14), s(20)), status.upper(), "DIM",
                 11, 600, 0.12, floor=0.7)
        y += s(22)
        fill(p, QtCore.QRectF(x0, y, w, s(2)), "B_GREEN")
        y += s(8)

        # The look, as big as the space allows, with what is overriding it.
        foot = s(76)
        look_h = max(s(40), self.height() - y - foot)
        holds = [label for on, label in ((snap["blackout"], "BLACKOUT"), (snap["strobe"], "STROBE"),
                                         (snap["chase"], "RAINBOW"), (snap["auto"], "AUTO"),
                                         (snap.get("theme", "ceiling") != "ceiling",
                                          snap.get("theme", "").upper())) if on]
        badge_font = font(11, 800, 0.1)
        bx = x0 + w
        for label in holds:
            bw = QtGui.QFontMetrics(badge_font).horizontalAdvance(label) + s(16)
            bx -= bw
            hot = label in ("BLACKOUT", "STROBE")
            r = QtCore.QRectF(bx, y + s(2), bw, s(20))
            fill(p, r, "RESERVED" if hot else "B_GREEN")
            text(p, r, label, "BG", badge_font, QtCore.Qt.AlignmentFlag.AlignCenter)
            bx -= s(4)
        text(p, QtCore.QRectF(x0, y, w, s(14)), "LOOK", "DIM", font(10, 700, 0.12))
        text_fit(p, QtCore.QRectF(x0, y + s(14), w, look_h - s(14)), snap["look_name"].upper(), "INK",
                 min(56, look_h / s(1) * 0.7), 800, floor=0.4)
        y += look_h

        # Brightness: the mod wheel. Never fully dark, so the bar starts at the floor.
        level = snap["brightness"]
        text(p, QtCore.QRectF(x0, y, w, s(14)), f"BRIGHTNESS {level * 100:.0f}% · MOD WHEEL",
             "DIM", font(10, 700, 0.12))
        bar = QtCore.QRectF(x0, y + s(16), w, s(6))
        fill(p, bar, "TRACK")
        done = QtCore.QRectF(bar)
        done.setWidth(bar.width() * (0.06 + 0.94 * level))
        fill(p, done, "B_GREEN")
        y += s(28)

        live = self.live
        bpm = live.bpm() if live is not None and live.fresh() else None
        tempo = f"{bpm:.0f} BPM" if bpm else ("CUES LIVE" if snap["cues"] else "NO CEILING CUES")
        text_fit(p, QtCore.QRectF(x0, y, w, s(16)),
                 f"PHONE {self.host.upper()} · SETUP PIN {snap['pin']} · {tempo}", "INK", 10.5, 700, 0.06,
                 floor=0.7)
        text_fit(p, QtCore.QRectF(x0, y + s(18), w, s(16)),
                 "B1-4 LOOK · B5 RAINBOW · B6 STROBE · B7 BLACKOUT · B8 AUTO · PITCH FLASH", "DESC",
                 10, 600, 0.06, floor=0.7)


class EffectLine(Section):
    """The ceiling effect in one band: name, preset tag and description. While an effect is armed
    it names that effect and which pad confirms it."""

    def paintEvent(self, _):
        m = self.model
        p = QtGui.QPainter(self)
        self.ground(p)
        pad = s(16)
        width = self.width() - 2 * pad
        armed = m.armed_effect is not None
        preview = m.preview_effect()
        name_font = font(21, 800)
        name_w = QtGui.QFontMetrics(name_font).horizontalAdvance(m.effect.name) + s(12)
        text(p, QtCore.QRectF(pad, s(6), name_w, s(26)), m.effect.name, "INK", name_font)
        if armed:
            tag = f"→ {preview.name.upper()} · CONFIRM ON PAD {self._pad_number(preview)}"
            tag_colour = "A_RED"
        elif m.preset_names[0]:
            tag = f"PRESET · {m.preset_names[0].upper()}"
            tag_colour = "RESERVED" if m.modified else "B_GREEN"
        else:
            tag = "NO PRESET" + (" · MODIFIED" if m.modified else "")
            tag_colour = "RESERVED" if m.modified else "DIM"
        text(p, QtCore.QRectF(pad + name_w, s(6), width - name_w, s(26)), tag, tag_colour,
             font(11.5, 700, 0.08))
        desc = preview.description if armed else m.effect.description
        text(p, QtCore.QRectF(pad, s(32), width, s(16)), desc, "DESC", font(11, 400))
        fill(p, QtCore.QRectF(pad, self.height() - s(2), width, s(2)), "RULE_IN")

    def _pad_number(self, effect):
        pads = self.model.effect_pads()
        for slot, item in enumerate(pads):
            if item is not None and item.index == effect.index:
                return slot + 1
        return "?"


class FixturePanel(Section):
    """Every patched fixture as a tile: its live colour and level, name and DMX address, grouped
    wash / beam / fx. A dark tile that should be lit is the first thing to look at."""

    GROUP_NAMES = {"wash": "WASH", "beam": "BEAMS", "fx": "EFFECTS"}

    def __init__(self, model):
        super().__init__(model)
        self.room = None

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.ground(p)
        pad = s(16)
        width = self.width() - 2 * pad
        y = s(6)
        text(p, QtCore.QRectF(pad, y, width, s(14)), "FIXTURES · LIVE OUTPUT", "DIM", font(10, 600, 0.16))
        y += s(20)
        if self.room is None:
            text(p, QtCore.QRectF(pad, y, width, s(16)), "NO ROOM LIGHTING", "DESC", font(11, 400))
            return
        fixtures = self.room.snapshot()["fixtures"]
        if not fixtures:
            text(p, QtCore.QRectF(pad, y, width, s(16)), "NO FIXTURES · ADD THEM ON THE PHONE PAGE",
                 "DESC", font(11, 400))
            return
        groups = [g for g in ("wash", "beam", "fx") if any(f["group"] == g for f in fixtures)]
        label_w = s(64)
        cols = max(4, max(sum(1 for f in fixtures if f["group"] == g) for g in groups))
        cols = min(cols, 8)
        gap = s(4)
        rows_needed = sum((sum(1 for f in fixtures if f["group"] == g) + cols - 1) // cols for g in groups)
        tile_h = min(s(64), (self.height() - y - s(6) - gap * (rows_needed - 1)) / max(1, rows_needed))
        tile_w = (width - label_w - gap * (cols - 1)) / cols
        for g in groups:
            members = [f for f in fixtures if f["group"] == g]
            text(p, QtCore.QRectF(pad, y, label_w, s(16)), self.GROUP_NAMES[g], "DIM", font(10, 700, 0.12))
            for k, f in enumerate(members):
                r = QtCore.QRectF(pad + label_w + (k % cols) * (tile_w + gap),
                                  y + (k // cols) * (tile_h + gap), tile_w, tile_h)
                self._tile(p, r, f)
            y += ((len(members) + cols - 1) // cols) * (tile_h + gap)

    def _tile(self, p, r, f):
        level = max(0.0, min(1.0, f["level"])) if f["enabled"] else 0.0
        rgb = [max(0.0, min(1.0, c)) * level for c in f["rgb"]]
        lit = QtGui.QColor.fromRgbF(*rgb)
        fill(p, r, COLOR["DISPLAY_OFF"] if level < 0.02 else lit)
        ink = "BG" if level > 0.02 and lit.lightnessF() > 0.55 else "INK"
        inner = r.adjusted(s(6), s(4), -s(6), -s(4))
        text_fit(p, QtCore.QRectF(inner.x(), inner.y(), inner.width(), s(15)), f["name"], ink,
                 11, 700, floor=0.7)
        note = f"DMX {f['address']}" if f["enabled"] else "OFF"
        if inner.height() > s(30):
            text(p, QtCore.QRectF(inner.x(), inner.bottom() - s(14), inner.width(), s(14)),
                 f"{note} · {level * 100:.0f}%", ink, font(9.5, 600, 0.06))


class KeyStrip(Section):
    """The 25 keys as palette swatches: black keys multi-colour palettes, white keys colour families.
    The chosen palette's key is outlined; a key lights while it is played."""

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.ground(p)
        m = self.model
        fill(p, QtCore.QRectF(0, 0, self.width(), s(2)), "RULE_IN")
        pad = s(16)
        chosen = m.setting("palette", "global")
        name = chosen.text() if chosen is not None else "?"
        text(p, QtCore.QRectF(pad, s(6), self.width() - 2 * pad, s(14)),
             f"KEYS · PALETTE {name.upper()} · BLACK MULTI-COLOUR, WHITE ONE COLOUR", "DIM", font(10, 600, 0.16))
        played = m.last_key[0] - model_mod.KEYS_BASE_NOTE if m.last_key else None
        current = int(chosen.value) if chosen is not None else -1
        gap = s(2)
        width = self.width() - 2 * pad
        cw = (width - 24 * gap) / 25
        y = s(24)
        for n in range(25):
            rect = QtCore.QRectF(pad + n * (cw + gap), y, cw, self.height() - y - s(8))
            index = model_mod.palette_for_note(model_mod.KEYS_BASE_NOTE + n)
            colors = m.palettes[index]["colors"] if index is not None and index < len(m.palettes) else []
            black = n in model_mod.BLACK_OFFSETS
            if played == n:
                fill(p, rect, "INK")
            elif colors:
                # Three bands down the key: the palette's start, middle and end.
                band = rect.height() / 3
                for k, c in enumerate((colors[0], colors[len(colors) // 2], colors[-1])):
                    fill(p, QtCore.QRectF(rect.x(), rect.y() + k * band, rect.width(), band + 0.5),
                         QtGui.QColor(c))
                if black:  # black keys sit lower-contrast, like the physical keys
                    fill(p, QtCore.QRectF(rect.x(), rect.bottom() - s(4), rect.width(), s(4)),
                         QtGui.QColor("#1B1918"))
            else:
                fill(p, rect, QtGui.QColor("#1B1918" if black else "#262322"))
            if index == current:
                p.setPen(QtGui.QPen(QtGui.QColor(COLOR["INK"]), s(2)))
                p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                p.drawRect(rect.adjusted(-s(1), -s(1), s(1), s(1)))


class MessageLane(Section):
    """One line: the armed countdown, the last message, or a dormant reminder."""

    def __init__(self, model, controller_present=lambda: True):
        super().__init__(model)
        self.controller_present = controller_present

    def paintEvent(self, _):
        m = self.model
        p = QtGui.QPainter(self)
        self.ground(p)
        fill(p, QtCore.QRectF(0, 0, self.width(), s(2)), "RULE")
        h = self.height()
        pad = s(16)
        exiting = m.exit_progress()
        if exiting is not None:                 # the exit chord is held: count it down
            fill(p, QtCore.QRectF(pad, (h - s(8)) / 2, s(8), s(8)), "RESERVED")
            label = "HOLD TO EXIT THE PANEL"
            label_font = font(11.5, 700, 0.06)
            w = QtGui.QFontMetrics(label_font).horizontalAdvance(label) + s(12)
            text(p, QtCore.QRectF(pad + s(14), 0, w, h), label, "INK", label_font)
            bar = QtCore.QRectF(pad + s(14) + w, (h - s(6)) / 2,
                                self.width() - pad * 2 - s(14) - w - s(46), s(6))
            fill(p, bar, "TRACK")
            done = QtCore.QRectF(bar)
            done.setWidth(bar.width() * exiting)
            fill(p, done, "RESERVED")
            left = model_mod.EXIT_HOLD_S * (1 - exiting)
            text(p, QtCore.QRectF(bar.right() + s(8), 0, s(40), h), f"{left:.1f} s",
                 "RESERVED", font(11, 700))
            return
        remaining = m.arm_remaining()
        fresh = m.message and time.monotonic() - getattr(m, "message_at", 0) < MESSAGE_S
        if remaining is None and not fresh:
            dormant = ("ANY PAGE: A5 STROBE (RATE K1) · A6 BLACKOUT · EXIT: HOLD B5+B6"
                       if self.controller_present() else
                       "NO CONTROLLER · KEYS: ←→ PICK KNOB, ↑↓ ADJUST, 1-8 BANK A, QWERTYUI BANK B")
            text_fit(p, QtCore.QRectF(pad, 0, self.width() - 2 * pad, h), dormant,
                     "DIM", 11.5, 600, 0.06, floor=0.85)
            return
        square = QtCore.QRectF(pad, (h - s(8)) / 2, s(8), s(8))
        fill(p, square, "B_GREEN" if "saved" in m.message else "A_RED")
        x = pad + s(14)
        message = (f"tap pad {self._armed_pad()} again for "
                   f"{m.preview_effect().name}") if remaining is not None else m.message
        msg_font = font(11.5, 700, 0.06)
        w = min(self.width() - x - pad, QtGui.QFontMetrics(msg_font).horizontalAdvance(
            message.upper()) + s(12))
        text(p, QtCore.QRectF(x, 0, w, h), message.upper(), "INK", msg_font)
        if remaining is None:
            return
        bar = QtCore.QRectF(x + w, (h - s(6)) / 2, self.width() - x - w - pad - s(46), s(6))
        fill(p, bar, "TRACK")
        done = QtCore.QRectF(bar)
        done.setWidth(bar.width() * (remaining / model_mod.ARM_S))
        fill(p, done, "A_RED")
        text(p, QtCore.QRectF(bar.right() + s(8), 0, s(40), h), f"{remaining:.1f} s",
             "A_RED", font(11, 700))

    def _armed_pad(self):
        target = self.model.armed_effect[0]
        for slot, effect in enumerate(self.model.effect_pads()):
            if effect is not None and effect.index == target:
                return slot + 1
        return "?"


class JoyRow(Section):
    LABELS = [("left", "◀", "PREV EFFECT"), ("right", "▶", "NEXT EFFECT"),
              ("up", "▲", "BOOST"), ("down", "▼", "DIM")]

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.ground(p)
        fill(p, QtCore.QRectF(0, 0, self.width(), s(2)), "RULE")
        cw = self.width() / 4
        for i, (direction, glyph, label) in enumerate(self.LABELS):
            rect = QtCore.QRectF(i * cw, s(2), cw, self.height() - s(2))
            amount = self.model.joy.get(direction, 0.0)
            if amount > 0:
                fill(p, rect, "CELL_HOT")
                bar = QtCore.QRectF(rect)
                bar.setWidth(rect.width() * amount)
                fill(p, bar, "TRACK")
            if i:
                fill(p, QtCore.QRectF(rect.x(), rect.y(), s(2), rect.height()), "RULE_IN")
            colour = "INK" if amount > 0 else "DIM"
            text(p, QtCore.QRectF(rect.x() + s(16), rect.y(), s(16), rect.height()), glyph,
                 colour, font(11.5, 700))
            text(p, QtCore.QRectF(rect.x() + s(34), rect.y(), rect.width() - s(40), rect.height()),
                 label, colour, font(11.5, 600, 0.08))


class PanelWindow(QtWidgets.QWidget):
    def __init__(self, model, link, midi_status=lambda: (False, "no controller")):
        super().__init__()
        self.model = model
        self.link = link
        self.midi_status = midi_status
        self.setWindowTitle("LightCeiling control panel")
        palette = self.palette()
        palette.setColor(QtGui.QPalette.ColorRole.Window, COLOR["BG"])
        self.setPalette(palette)
        self.setAutoFillBackground(True)

        self.status = StatusStrip(model, link, midi_status)
        self.pulse = Pulse()
        self.pulse.setParent(self.status)
        self.caption_a = BankCaption(model, "A", "BANK A", self._bank_a_hint)
        self.caption_b = BankCaption(model, "B", "BANK B", self._bank_b_hint)
        self.bank_a = PadGrid(model, "A", self._pad_label)
        self.bank_b = PadGrid(model, "B", self._pad_label)
        import live as live_mod
        self.live = live_mod.LiveState()
        if hasattr(link, "outbox"):
            link.on_live = self.live.feed       # the link polls cues while this is set
        self.room = None                        # dmx.room.Room, set by attach_room
        self.router = None
        self.send = model.apply                 # keyboard pads go where MPK pads would
        self.room_status = RoomStatus(model, self.live)
        self.knobs = [KnobCell(model, i) for i in range(8)]
        self.effect_line = EffectLine(model)
        self.fixtures = FixturePanel(model)
        self._palette_sent = None
        self.keys = KeyStrip(model)
        self.lane = MessageLane(model, lambda: midi_status()[0])
        self.joy = JoyRow(model)

        left = QtWidgets.QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        left.addWidget(self.caption_a)
        left.addWidget(self.bank_a)
        left.addWidget(self.caption_b)
        left.addWidget(self.bank_b)
        left.addWidget(self.room_status, 1)

        knob_grid = QtWidgets.QGridLayout()
        knob_grid.setContentsMargins(0, 0, 0, 0)
        knob_grid.setSpacing(0)
        for i, cell in enumerate(self.knobs):
            knob_grid.addWidget(cell, i // 4, i % 4)
        self.knob_holder = QtWidgets.QWidget()
        self.knob_holder.setLayout(knob_grid)

        right = QtWidgets.QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self.knob_holder)
        right.addWidget(self.effect_line)
        right.addWidget(self.fixtures, 1)
        right.addWidget(self.keys)

        middle = QtWidgets.QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        self.left_holder = QtWidgets.QWidget()
        self.left_holder.setLayout(left)
        middle.addWidget(self.left_holder)
        self.right_holder = QtWidgets.QWidget()
        self.right_holder.setLayout(right)
        middle.addWidget(self.right_holder, 1)

        bottom = QtWidgets.QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(0)
        bottom.addWidget(self.lane)
        bottom.addWidget(self.joy, 1)
        self.bottom_holder = QtWidgets.QWidget()
        self.bottom_holder.setLayout(bottom)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.status)
        root.addLayout(middle, 1)
        root.addWidget(self.bottom_holder)

        self.bridge = Bridge()
        self.bridge.changed.connect(self._on_change)
        model.listen(self.bridge.changed.emit)

        self._dirty = set()
        self._header_state = None
        self._flush = QtCore.QTimer(self)
        self._flush.timeout.connect(self._repaint_dirty)
        self._flush.start(int(1000 / REPAINT_HZ))
        self._tick = QtCore.QTimer(self)
        self._tick.timeout.connect(self._refresh)
        self._tick.start(250)
        self._room_tick = QtCore.QTimer(self)
        self._room_tick.timeout.connect(self._refresh_room)
        self._room_tick.start(100)

    def attach_room(self, room, router):
        """Room lighting on: Bank B shows the room looks, the bottom panes show the room."""
        self.room, self.router = room, router
        self.room_status.room = room
        self.fixtures.room = room
        self.send = router.send
        room.listen(lambda: self.bridge.changed.emit("room"))
        self._refit()
        self._on_change("room")

    # -- geometry -----------------------------------------------------------------
    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Scale to whichever axis is tighter. Height alone made a 4:3 screen (1024x768) draw
        # text larger than 720p in 20% less width, clipping pads and the status strip.
        _scale["s"] = min(self.height() / BASE_H, self.width() / BASE_W)
        # A screen taller than 16:9 has height to spare: most of it goes to the pads and knobs,
        # whose labels benefit, and the rest to the stretchy preview and reserved areas.
        spare = max(0.0, self.height() - s(BASE_H))
        left_w = int(self.width() * 552 / 1280)
        self.left_holder.setFixedWidth(left_w)
        self.lane.setFixedWidth(left_w)
        self.status.setFixedHeight(int(s(34)))
        self.pulse.setGeometry(0, 0, int(s(16)), int(s(34)))
        self.caption_a.setFixedHeight(int(s(24)))
        self.caption_b.setFixedHeight(int(s(24)))
        self.bank_a.setFixedHeight(int(s(137) + spare * 0.25))
        self.bank_b.setFixedHeight(int(s(137) + spare * 0.25))
        self.knob_holder.setFixedHeight(int(s(336) + spare * 0.35))
        self.keys.setFixedHeight(int(s(56)))
        self.effect_line.setFixedHeight(int(s(56)))
        self.bottom_holder.setFixedHeight(int(s(34)))
        # Child sizes settle after this event, so fit the type once the layout has run.
        QtCore.QTimer.singleShot(0, self._refit)

    def _refit(self):
        """Pick the shared type sizes for the current screen size and labels (see _fit)."""
        m = self.model
        # Knobs: names up to two lines, as large as all eight allow; descriptions fill the rest.
        cell = self.knobs[0]
        if cell.width() < 20 or cell.height() < 20:
            return
        pad = s(KNOB_PAD)
        inner_w = cell.width() - 2 * pad - s(2)
        tag_w = QtGui.QFontMetrics(font(10, 700, 0.12)).horizontalAdvance("K8") + s(8)
        settings = m.page_settings()
        names = [st.label for st in settings] or ["—"]
        descs = [d for d in (KnobCell.describe(st) for st in settings) if d] or ["x"]
        name_w = inner_w - tag_w

        def lines_at(px):
            heights = [wrapped_height(n, px, 600, name_w) for n in names]
            return max(1 if h is None else round(h / line_height(px, 600)) for h in heights)

        def desc_room(px, lines):
            return (cell.height() - pad - lines * line_height(px, 600) - s(8) - s(KNOB_RING)
                    - s(10) - s(12))

        # Names and descriptions share the cell's height, so size them together: take the largest
        # name that still leaves the descriptions at least their design size, and give the
        # descriptions whatever that leaves. A bigger name never shrinks the text under it.
        name_px, lines = 12.5, lines_at(12.5)
        top_name = largest_size(names, 12.5, 17, 600, name_w, max_lines=2)
        size = top_name
        while size >= 12.5:
            n_lines = lines_at(size)
            if largest_size(descs, 11, 14, 400, inner_w, height=desc_room(size, n_lines)) >= 11:
                name_px, lines = size, n_lines
                break
            size -= 0.5
        desc_px = largest_size(descs, 11, 14, 400, inner_w, height=desc_room(name_px, lines))
        # Pads: one label size for both banks, wrapping onto two lines.
        grid = self.bank_a
        cw = (grid.width() - s(32) - 3 * s(5)) / 4
        ch = (grid.height() - s(5)) / 2
        pad_w = cw - s(18)
        pad_h = ch - s(12) - s(PAD_NUMBER_H) - s(PAD_STATE_H)
        pad_labels = [self._pad_label(bank, slot)[0] or "—" for bank in "AB" for slot in range(8)]
        pad_px = largest_size(pad_labels, 14.5, 21, 700, pad_w, height=pad_h, max_lines=2)

        new = {"knob_name": name_px, "knob_name_lines": max(1, min(2, lines)),
               "knob_desc": desc_px, "pad_label": pad_px}
        if new != _fit:
            _fit.update(new)
            for widget in (*self.knobs, self.bank_a, self.bank_b):
                widget.update()

    # -- labels -------------------------------------------------------------------
    def _bank_a_hint(self):
        m = self.model
        hint = "EFFECTS · TAP TWICE TO CHANGE"
        if m.effect_pages() > 1:
            hint += f" · {m.effect_page + 1}/{m.effect_pages()}"
        return hint

    def _room_owns_b(self):
        return self.room is not None and not (self.router is not None and self.router.extras)

    def _bank_b_hint(self):
        if self.room is None:
            return "TOGGLES · PRESETS · PAGE · TRIGGER"
        if self._room_owns_b():
            return "ROOM LIGHTS · HOLD A8 FOR CEILING EXTRAS"
        return "CEILING EXTRAS · RELEASE A8 FOR THE ROOM"

    def _pad_label(self, bank, slot):
        """(label, state line, appearance) for one pad."""
        m = self.model
        if bank == "B" and self._room_owns_b():
            return self.room.pad_states()[slot]
        if bank == "A":
            if slot == model_mod.STROBE_PAD:
                rate = m.setting(model_mod.RESERVED_KNOB, "global")
                bpm = int(rate.value) if rate else 0
                return "Strobe", f"HOLD · {bpm}", "reserved"   # BPM is on K1; the pad is narrow
            if slot == model_mod.BLACKOUT_PAD:
                return "Blackout", "HOLD", "selected" if m.blacked_out else "reserved"
            if slot == model_mod.NEXT_PAGE_PAD:
                page = f"{m.effect_page + 1}/{max(1, m.effect_pages())}"
                if self.room is not None:
                    extras = self.router is not None and self.router.extras
                    return "More", "EXTRAS" if extras else f"{page} · HOLD", "on" if extras else "idle"
                return "More", page, "idle"
            effect = m.effect_pads()[slot]
            if effect is None:
                return None, None, "empty"
            if m.armed_effect is not None and m.armed_effect[0] == effect.index:
                left = m.arm_remaining()
                return effect.name, f"TAP AGAIN · {left:.1f} s" if left else "TAP AGAIN", "armed"
            if effect.index == m.effect_index:
                return effect.name, None, "selected"
            return effect.name, None, "idle"

        if slot in model_mod.TOGGLE_PADS:
            setting = m.toggle_pads()[model_mod.TOGGLE_PADS.index(slot)]
            if setting is None:
                return None, None, "empty"
            on = setting.value >= 0.5
            return setting.label, "ON" if on else "OFF", "on" if on else "idle"
        if slot == model_mod.NEXT_PAGE_PAD and m.b8_role() == "trigger":
            return m.effect.trigger, "HOLD" if m.triggering else "TRIGGER", "on" if m.triggering else "idle"
        if slot in m.preset_pads():
            index = m.preset_pads().index(slot)
            name = m.preset_names[index] if index < len(m.preset_names) else None
            return f"Preset {index + 1}", (name.upper() if name else "EMPTY"), "idle"
        if slot == model_mod.KNOB_PAGE_PAD:
            nxt = PAGES[(PAGES.index(m.page) + 1) % len(PAGES)]
            return "Knobs", f"→ {nxt.upper()}", "idle"
        return "More", f"GROUP {m.knob_bank + 1}/{m.knob_banks()}", "idle"

    # -- repaints -----------------------------------------------------------------
    @QtCore.Slot(str)
    def _on_change(self, topic):
        if topic in ("effect", "page", "presets"):
            self._refit()                       # new labels: the shared sizes may change
        if topic.startswith("knob:"):
            self._dirty.add(self.knobs[int(topic.split(":")[1])])
            self._dirty.add(self.lane)
        elif topic in ("knobs", "page", "effect", "presets"):
            self._dirty.update(self.knobs)
            self._dirty.add(self.keys)          # the chosen palette is outlined on the keys
        if topic in ("pads", "effect", "page", "presets", "preview"):
            self._dirty.update((self.bank_a, self.bank_b, self.caption_a, self.lane))
        if topic in ("effect", "preview", "presets"):
            self._dirty.add(self.effect_line)
        if topic == "room":
            labels = tuple(self._pad_label("B", slot)[0] for slot in range(8))
            if labels != getattr(self, "_room_labels", None):
                self._room_labels = labels      # pad text changed (extras on/off): resize type
                self._refit()
            self._dirty.update((self.bank_a, self.bank_b, self.caption_b, self.room_status))
        if topic in ("page", "presets"):
            self._dirty.update((self.caption_b, self.status))
        if topic == "joystick":
            self._dirty.add(self.joy)
        if topic == "keys":
            self._dirty.add(self.keys)

    def _repaint_dirty(self):
        for widget in self._dirty:
            widget.update()
        self._dirty.clear()

    def _refresh_room(self):
        """Ten times a second: the room panes follow the live output; the ceiling palette goes
        to the room so the PARs wear the ceiling's colours."""
        if self.room is None:
            if self.live.version != getattr(self, "_live_version", -1):
                self._live_version = self.live.version
                self.room_status.update()
            return
        self.room_status.update()
        self.fixtures.update()
        bpm = self.model.strobe_bpm()
        if bpm:
            self.room.set_strobe_bpm(bpm)       # K1 sets the room strobe rate too
        palette = self.model.setting("palette", "global")
        index = int(palette.value) if palette is not None else None
        if index != self._palette_sent and index is not None and index < len(self.model.palettes):
            self._palette_sent = index
            colors = []
            for c in self.model.palettes[index].get("colors", []):
                q = QtGui.QColor(c)
                colors.append((q.redF(), q.greenF(), q.blueF()))
            self.room.set_palette(colors, index)

    def _refresh(self):
        """Slow tick: status text, the highlight fading, and the arming and exit countdowns."""
        m = self.model
        if m.exit_progress() is not None:
            self.lane.update()
            if m.exit_due():
                self.close()                    # exit code 0: the kiosk drops to a shell
                return
        state = (getattr(self.link, "status", ""), self.midi_status()[1], m.page, m.knob_bank,
                 m.effect_index)
        if state != self._header_state:
            self._header_state = state
            self.status.update()
        if m.last_knob and 0 < time.monotonic() - m.last_knob[1] < HIGHLIGHT_S + 0.4:
            self.knobs[m.last_knob[0]].update()
        if m.armed_effect is not None:
            self.bank_a.update()                # countdown on the armed pad and in the lane
            self.lane.update()
            if m.expire_arm():
                self.effect_line.update()
        elif m.message and time.monotonic() - getattr(m, "message_at", 0) < MESSAGE_S + 0.3:
            self.lane.update()

    # ---------------------------------------------------------------- keyboard fallback
    # Every control has a key, so the panel is usable with no MPK attached (or while it is
    # unplugged). Hold-type controls follow key press and release, ignoring auto-repeat.
    BANK_A_KEYS = "12345678"
    BANK_B_KEYS = "qwertyui"
    JOY_KEYS = {QtCore.Qt.Key.Key_Z: "left", QtCore.Qt.Key.Key_X: "right",
                QtCore.Qt.Key.Key_C: "up", QtCore.Qt.Key.Key_V: "down"}

    def keyPressEvent(self, event):
        from midi_in import Joy, Knob
        if event.isAutoRepeat() and event.key() in self.JOY_KEYS:
            return                                  # holds must not retrigger
        key, model = event.key(), self.model
        step = 10 if event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier else 1

        # On the Potato's console the panel owns the keyboard, so Ctrl+C arrives as a key rather
        # than a signal. Treat it (and Ctrl+Q) as quit, not as the "c" boost key.
        ctrl = event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier
        if key == QtCore.Qt.Key.Key_Escape or (ctrl and key in (QtCore.Qt.Key.Key_C,
                                                                QtCore.Qt.Key.Key_Q)):
            self.close()
        elif key == QtCore.Qt.Key.Key_Left:
            model.select_knob(-1)
        elif key == QtCore.Qt.Key.Key_Right:
            model.select_knob(1)
        elif key in (QtCore.Qt.Key.Key_Up, QtCore.Qt.Key.Key_Down):
            if model.selected_knob is None:
                model.select_knob(0)
            else:
                model.apply(Knob(model.selected_knob,
                                 step if key == QtCore.Qt.Key.Key_Up else -step))
        elif event.text() and event.text() in self.BANK_A_KEYS:
            self._pad_key("A", self.BANK_A_KEYS.index(event.text()), True)
        elif event.text() and event.text().lower() in self.BANK_B_KEYS:
            self._pad_key("B", self.BANK_B_KEYS.index(event.text().lower()), True)
        elif key in self.JOY_KEYS:
            model.apply(Joy(self.JOY_KEYS[key], 1.0))
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        from midi_in import Joy
        if event.isAutoRepeat():
            return
        key = event.key()
        if event.text() and event.text() in self.BANK_A_KEYS:
            self._pad_key("A", self.BANK_A_KEYS.index(event.text()), False)
        elif event.text() and event.text().lower() in self.BANK_B_KEYS:
            self._pad_key("B", self.BANK_B_KEYS.index(event.text().lower()), False)
        elif key in self.JOY_KEYS:
            self.model.apply(Joy(self.JOY_KEYS[key], 0.0))
        else:
            super().keyReleaseEvent(event)

    def _pad_key(self, bank, index, pressed):
        """A key behaves exactly like the pad: press and release, so holds still work."""
        from midi_in import Pad
        self.send(Pad(bank, index, pressed, 100 if pressed else 0))

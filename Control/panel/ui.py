"""The panel screen: a labelled picture of the controller.

Layout follows the MPK: pads on the left, knobs on the right, joystick and keyboard along the
bottom. Everything scales with the window, so the same code fits 1280x720 or a smaller display.
Repaints are per widget, which is what keeps the Potato comfortable (see PANEL_PLAN.md).
"""

import time

from PySide6 import QtCore, QtGui, QtWidgets

import model as model_mod
from model import PAGES

BG = QtGui.QColor(14, 15, 18)
PANEL = QtGui.QColor(26, 28, 34)
PANEL_HI = QtGui.QColor(38, 42, 52)
TEXT = QtGui.QColor(232, 233, 238)
DIM = QtGui.QColor(138, 142, 152)
ACCENT = QtGui.QColor(60, 190, 255)
WARM = QtGui.QColor(255, 176, 66)
OK = QtGui.QColor(120, 220, 140)
BAD = QtGui.QColor(240, 100, 100)
HIGHLIGHT_S = 1.2           # how long a just-touched control stays lit
REPAINT_HZ = 30             # upper bound on redraws, whatever the controller sends


def font(px, bold=False):
    f = QtGui.QFont()
    f.setPixelSize(max(9, int(px)))
    f.setBold(bold)
    return f


def rounded(painter, rect, color, radius=6):
    path = QtGui.QPainterPath()
    path.addRoundedRect(QtCore.QRectF(rect), radius, radius)
    painter.fillPath(path, color)


class Bridge(QtCore.QObject):
    """Carries model notifications from the MIDI thread to the Qt thread."""
    changed = QtCore.Signal(str)


class KnobCell(QtWidgets.QWidget):
    def __init__(self, index, model):
        super().__init__()
        self.index = index
        self.model = model
        self.setMinimumHeight(40)

    def paintEvent(self, _):
        settings = self.model.page_settings()
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        recent = (self.model.last_knob and self.model.last_knob[0] == self.index
                  and time.monotonic() - self.model.last_knob[1] < HIGHLIGHT_S)
        rounded(p, self.rect().adjusted(0, 0, -1, -1), PANEL_HI if recent else PANEL)
        h = self.height()
        pad = h * 0.12
        if self.index >= len(settings):
            p.setFont(font(h * 0.18))
            p.setPen(DIM)
            p.drawText(QtCore.QRectF(pad, pad, self.width() - 2 * pad, h - 2 * pad),
                       QtCore.Qt.AlignmentFlag.AlignTop, f"K{self.index + 1}   —")
            return
        s = settings[self.index]
        w = self.width()
        inner = w - 2 * pad
        # One scale for the whole cell, so wide-but-short cells stay readable.
        base = min(h * 0.20, w * 0.085)
        name_font, value_font, desc_font = font(base, bold=True), font(base), font(base * 0.82)
        # Centre the name/bar/description block in the cell.
        block = base * 1.7 + max(5.0, base * 0.42) + base * 0.35 + base * 3.4
        top = max(pad * 0.5, (h - block) / 2)
        # The value gets exactly the width it needs, the knob number a small tag, and the name
        # whatever is left over (shrinking before it elides).
        value_text = s.text()
        value_w = min(inner * 0.5,
                      QtGui.QFontMetrics(value_font).horizontalAdvance(value_text) + base * 0.4)
        tag_font = font(base * 0.75)
        tag = f"K{self.index + 1}"
        tag_w = QtGui.QFontMetrics(tag_font).horizontalAdvance(tag + " ")
        p.setFont(tag_font)
        p.setPen(DIM)
        p.drawText(QtCore.QRectF(pad, top, tag_w, base * 1.5),
                   int(QtCore.Qt.AlignmentFlag.AlignVCenter), tag)
        name_rect = QtCore.QRectF(pad + tag_w, top, inner - value_w - tag_w, base * 1.5)
        for scale in (1.0, 0.9, 0.8, 0.7, 0.6):
            name_font = font(base * scale, bold=True)
            if QtGui.QFontMetrics(name_font).horizontalAdvance(s.name) <= name_rect.width():
                break
        p.setFont(name_font)
        p.setPen(TEXT)
        name = QtGui.QFontMetrics(name_font).elidedText(
            s.name, QtCore.Qt.TextElideMode.ElideRight, int(name_rect.width()))
        p.drawText(name_rect, int(QtCore.Qt.AlignmentFlag.AlignVCenter), name)
        p.setFont(value_font)
        p.setPen(ACCENT if recent else TEXT)
        p.drawText(QtCore.QRectF(pad + inner - value_w, top, value_w, base * 1.5),
                   int(QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignRight),
                   value_text)
        bar_y = top + base * 1.7
        bar = QtCore.QRectF(pad, bar_y, inner, max(5.0, base * 0.42))
        rounded(p, bar, QtGui.QColor(50, 53, 62), bar.height() / 2)
        fill = QtCore.QRectF(bar)
        fill.setWidth(max(2.0, bar.width() * s.fraction()))
        rounded(p, fill, ACCENT if recent else QtGui.QColor(70, 130, 170), bar.height() / 2)
        p.setFont(desc_font)
        p.setPen(DIM)
        desc_rect = QtCore.QRectF(pad, bar.bottom() + base * 0.35, inner,
                                  max(0.0, h - bar.bottom() - base * 0.5 - pad))
        p.drawText(desc_rect, int(QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.TextFlag.TextWordWrap),
                   s.description)


class PadGrid(QtWidgets.QWidget):
    """One bank: pads 5-8 on top, 1-4 below, as on the controller."""

    def __init__(self, bank, model, labeller):
        super().__init__()
        self.bank = bank
        self.model = model
        self.labeller = labeller

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        gap = max(3, int(h * 0.03))
        cw = (w - 3 * gap) / 4
        ch = (h - gap) / 2
        active_bank = self.model.bank == self.bank
        for slot in range(8):
            row = 0 if slot >= 4 else 1                  # pads 5-8 on the top row
            col = slot % 4
            rect = QtCore.QRectF(col * (cw + gap), row * (ch + gap), cw, ch)
            label, selected = self.labeller(self.bank, slot)
            down = (self.bank, slot) in self.model.pads_down
            color = PANEL
            if selected:
                color = QtGui.QColor(38, 70, 90)
            if down:
                color = QtGui.QColor(60, 120, 150)
            rounded(p, rect, color)
            if selected:
                p.setPen(QtGui.QPen(ACCENT, 2))
                p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            p.setPen(DIM if not active_bank else TEXT)
            p.setFont(font(ch * 0.2, bold=selected))
            p.drawText(rect.adjusted(6, 4, -6, -4),
                       int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop),
                       f"{slot + 1}")
            p.setFont(font(ch * 0.23, bold=selected))
            p.setPen(TEXT if label else DIM)
            p.drawText(rect.adjusted(6, ch * 0.28, -6, -4),
                       int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop
                           | QtCore.Qt.TextFlag.TextWordWrap),
                       label or "—")


class JoyRow(QtWidgets.QWidget):
    LABELS = [("left", "◀ prev effect"), ("right", "next effect ▶"),
              ("up", "▲ boost"), ("down", "▼ dim")]

    def __init__(self, model):
        super().__init__()
        self.model = model

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        gap = max(3, int(w * 0.01))
        cw = (w - 3 * gap) / 4
        for i, (direction, label) in enumerate(self.LABELS):
            rect = QtCore.QRectF(i * (cw + gap), 0, cw, h)
            amount = self.model.joy.get(direction, 0.0)
            rounded(p, rect, PANEL)
            if amount > 0:
                fill = QtCore.QRectF(rect)
                fill.setWidth(rect.width() * amount)
                rounded(p, fill, QtGui.QColor(60, 110, 140))
            p.setPen(TEXT if amount else DIM)
            p.setFont(font(h * 0.42, bold=bool(amount)))
            p.drawText(rect, int(QtCore.Qt.AlignmentFlag.AlignCenter), label)


class KeyStrip(QtWidgets.QWidget):
    """25 keys (C to C), lighting up as played. Unmapped for now."""

    BLACK = {1, 3, 6, 8, 10}
    FIRST_NOTE = 48

    def __init__(self, model):
        super().__init__()
        self.model = model

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        w, h = self.width(), self.height()
        whites = [n for n in range(25) if n % 12 not in self.BLACK]
        kw = w / len(whites)
        played = self.model.last_key[0] - self.FIRST_NOTE if self.model.last_key else None
        x = 0
        positions = {}
        for n in range(25):
            if n % 12 in self.BLACK:
                continue
            positions[n] = x
            rect = QtCore.QRectF(x + 1, 0, kw - 2, h)
            lit = played == n
            p.fillRect(rect, QtGui.QColor(90, 180, 220) if lit else QtGui.QColor(228, 229, 234))
            x += kw
        for n in range(25):
            if n % 12 not in self.BLACK:
                continue
            left = max(k for k in positions if k < n)
            rect = QtCore.QRectF(positions[left] + kw * 0.62, 0, kw * 0.62, h * 0.6)
            lit = played == n
            p.fillRect(rect, QtGui.QColor(40, 130, 170) if lit else QtGui.QColor(28, 30, 36))


class Header(QtWidgets.QWidget):
    def __init__(self, model, link, midi_status):
        super().__init__()
        self.model = model
        self.link = link
        self.midi_status = midi_status

    def paintEvent(self, _):
        m = self.model
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setFont(font(h * 0.17))
        link_ok = getattr(self.link, "connected", False)
        p.setPen(OK if link_ok else BAD)
        p.drawText(QtCore.QRectF(0, 0, w, h * 0.26), int(QtCore.Qt.AlignmentFlag.AlignVCenter),
                   f"● {self.link.status}")
        midi_ok, midi_text = self.midi_status()
        p.setPen(OK if midi_ok else BAD)
        p.drawText(QtCore.QRectF(w * 0.34, 0, w * 0.4, h * 0.26),
                   int(QtCore.Qt.AlignmentFlag.AlignVCenter), f"● {midi_text}")
        p.setPen(DIM)
        p.drawText(QtCore.QRectF(0, 0, w, h * 0.26),
                   int(QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignRight),
                   "page: " + "   ".join(("[" + x.upper() + "]") if x == m.page else x for x in PAGES)
                   + (f"   knobs {m.knob_bank + 1}/{m.knob_banks()}" if m.knob_banks() > 1 else ""))
        p.setFont(font(h * 0.34, bold=True))
        p.setPen(TEXT)
        p.drawText(QtCore.QRectF(0, h * 0.26, w * 0.6, h * 0.42),
                   int(QtCore.Qt.AlignmentFlag.AlignVCenter), m.effect.name)
        preset = next((n for n in m.preset_names if n), None)
        p.setFont(font(h * 0.2))
        p.setPen(WARM if m.modified else DIM)
        p.drawText(QtCore.QRectF(w * 0.6, h * 0.26, w * 0.4, h * 0.42),
                   int(QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignRight),
                   (preset or "no preset") + (" (modified)" if m.modified else ""))
        p.setFont(font(h * 0.18))
        p.setPen(DIM)
        p.drawText(QtCore.QRectF(0, h * 0.68, w, h * 0.32),
                   int(QtCore.Qt.AlignmentFlag.AlignVCenter),
                   m.message or m.effect.description)


class PanelWindow(QtWidgets.QWidget):
    def __init__(self, model, link, midi_status=lambda: (False, "no controller")):
        super().__init__()
        self.model = model
        self.link = link
        self.midi_status = midi_status
        self.setWindowTitle("LightCeiling control panel")
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QtGui.QPalette.ColorRole.Window, BG)
        self.setPalette(palette)

        self._captions = []
        self.header = Header(model, link, midi_status)
        self.bank_a = PadGrid("A", model, self._pad_label)
        self.bank_b = PadGrid("B", model, self._pad_label)
        self.knobs = [KnobCell(i, model) for i in range(8)]
        self.joy = JoyRow(model)
        self.keys = KeyStrip(model)

        knob_grid = QtWidgets.QGridLayout()
        knob_grid.setSpacing(6)
        for i, cell in enumerate(self.knobs):
            knob_grid.addWidget(cell, i // 4, i % 4)

        pads = QtWidgets.QVBoxLayout()
        pads.setSpacing(6)
        pads.addWidget(self._caption("BANK A · effects"))
        pads.addWidget(self.bank_a, 1)
        pads.addWidget(self._caption(
            "BANK B · toggles · presets (tap recall, hold save) · knob page · more"))
        pads.addWidget(self.bank_b, 1)

        middle = QtWidgets.QHBoxLayout()
        middle.setSpacing(10)
        middle.addLayout(pads, 5)
        middle.addLayout(knob_grid, 6)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)
        root.addWidget(self.header, 3)
        root.addLayout(middle, 11)
        root.addWidget(self.joy, 1)
        root.addWidget(self.keys, 2)

        self.bridge = Bridge()
        self.bridge.changed.connect(self._on_change)
        model.listen(self.bridge.changed.emit)

        # Repaints are collected and flushed at REPAINT_HZ, so a knob spin or joystick sweep
        # can't drive the frame rate (and the CPU) up on the Potato.
        self._dirty = set()
        self._header_state = None
        self._flush = QtCore.QTimer(self)
        self._flush.timeout.connect(self._repaint_dirty)
        self._flush.start(int(1000 / REPAINT_HZ))
        self._tick = QtCore.QTimer(self)
        self._tick.timeout.connect(self._refresh)
        self._tick.start(250)                       # status text and highlight fade

    def _caption(self, text):
        label = QtWidgets.QLabel(text)
        label.setStyleSheet(f"color: rgb({DIM.red()},{DIM.green()},{DIM.blue()});")
        self._captions.append(label)
        return label

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for label in self._captions:                # captions scale with the window
            label.setFont(font(self.height() * 0.022))

    def _pad_label(self, bank, slot):
        """(label, highlighted) for one pad. Bank A is the effect list; bank B is fixed:
        four toggles, two presets, the knob page, then paging."""
        m = self.model
        if bank == "A":
            if slot == model_mod.NEXT_PAGE_PAD and m.effect_pages() > 1:
                return f"more effects  {m.effect_page + 1}/{m.effect_pages()}", False
            effect = m.effect_pads()[slot]
            if effect is None:
                return None, False
            return effect.name, effect.index == m.effect_index
        if slot in model_mod.TOGGLE_PADS:
            setting = m.toggle_pads()[model_mod.TOGGLE_PADS.index(slot)]
            if setting is None:
                return None, False
            return f"{setting.name}\n{setting.text()}", setting.value >= 0.5
        if slot in model_mod.PRESET_PADS:
            index = model_mod.PRESET_PADS.index(slot)
            return m.preset_names[index] or f"preset {index + 1}\n(hold to save)", False
        if slot == model_mod.KNOB_PAGE_PAD:
            return f"knobs: {m.page}", False
        pages = []
        if m.knob_banks() > 1:
            pages.append(f"knobs {m.knob_bank + 1}/{m.knob_banks()}")
        if m.toggle_pages() > 1:
            pages.append(f"toggles {m.toggle_page + 1}/{m.toggle_pages()}")
        return ("more\n" + ", ".join(pages)) if pages else None, False

    @QtCore.Slot(str)
    def _on_change(self, topic):
        if topic.startswith("knob:"):
            self._dirty.add(self.knobs[int(topic.split(":")[1])])
        elif topic in ("knobs", "page", "effect", "presets"):
            self._dirty.update(self.knobs)
        if topic in ("pads", "effect", "page", "presets"):
            self._dirty.update((self.bank_a, self.bank_b))
        if topic == "joystick":
            self._dirty.add(self.joy)
        if topic == "keys":
            self._dirty.add(self.keys)
        if topic in ("effect", "page", "presets"):
            self._dirty.add(self.header)            # otherwise _refresh repaints it when it changes

    def _repaint_dirty(self):
        for widget in self._dirty:
            widget.update()
        self._dirty.clear()

    def _refresh(self):
        """Low-rate housekeeping: status text that changes on its own, and the highlight fading."""
        m = self.model
        state = (getattr(self.link, "status", ""), self.midi_status()[1], m.page, m.knob_bank,
                 m.effect_index, m.message, m.modified)
        if state != self._header_state:
            self._header_state = state
            self.header.update()
        if m.last_knob and 0 < time.monotonic() - m.last_knob[1] < HIGHLIGHT_S + 0.4:
            self.knobs[m.last_knob[0]].update()     # one repaint after the highlight expires

    # Keyboard stand-ins, so the panel can be driven without the controller.
    def keyPressEvent(self, event):
        from midi_in import Knob
        key = event.key()
        step = -1 if event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier else 1
        if key == QtCore.Qt.Key.Key_Escape:
            self.close()
        elif QtCore.Qt.Key.Key_1 <= key <= QtCore.Qt.Key.Key_8:
            self.model.apply(Knob(key - QtCore.Qt.Key.Key_1, step))
        elif key == QtCore.Qt.Key.Key_Right:
            self.model.select_effect(self.model.effect_index + 1)
        elif key == QtCore.Qt.Key.Key_Left:
            self.model.select_effect(self.model.effect_index - 1)
        elif key in (QtCore.Qt.Key.Key_F1, QtCore.Qt.Key.Key_F2, QtCore.Qt.Key.Key_F3):
            self.model.set_page(PAGES[key - QtCore.Qt.Key.Key_F1])
        else:
            super().keyPressEvent(event)

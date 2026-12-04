"""Room page cells. They paint with the ceiling page's own pad and knob painters
(ui.paint_pad / ui.paint_knob), so both pages are one design."""
import time

from PySide6 import QtCore, QtGui, QtWidgets
import ui as style


class PadTile(QtWidgets.QPushButton):
    def __init__(self, bank, index):
        super().__init__()
        self.bank, self.index = bank, index
        self.label, self.state, self.kind = "", None, "empty"
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self.setMinimumSize(60, 48)

    def show_pad(self, label, state=None, kind=None):
        kind = kind or ("idle" if label else "empty")
        if (label, state, kind) != (self.label, self.state, self.kind):
            self.label, self.state, self.kind = label, state, kind
            self.setText(f"{self.bank}{self.index + 1}\n{label}")
            self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        style.fill(p, self.rect(), "BG")
        gap = style.s(5)
        rect = QtCore.QRectF(self.rect()).adjusted(gap / 2, gap / 2, -gap / 2, -gap / 2)
        style.paint_pad(p, rect, f"{self.bank}{self.index + 1}", self.label or None, self.state,
                        self.kind, self.isDown())


class KnobTile(QtWidgets.QWidget):
    def __init__(self, index, adjust):
        super().__init__()
        self.index, self.adjust = index, adjust
        self.name, self.fraction, self.number, self.unit, self.desc = None, 0.0, "", "", ""
        self.hot_at = -1e9
        self.setMinimumSize(100, 110)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)

    def show_knob(self, name, fraction=0.0, number="", unit="", desc=""):
        new = (name, round(fraction, 4), number, unit, desc)
        old = (self.name, round(self.fraction, 4), self.number, self.unit, self.desc)
        if new != old:
            if name == self.name and (number != self.number):
                self.hot_at = time.monotonic()
            self.name, self.fraction, self.number, self.unit, self.desc = name, fraction, number, unit, desc
            self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        hot = time.monotonic() - self.hot_at < 1.2
        style.paint_knob(p, QtCore.QRectF(self.rect()), f"K{self.index + 1}", self.name,
                         self.fraction, self.number, self.unit, self.desc, hot)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.adjust(self.index, -1 if event.position().x() < self.width()/2 else 1)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.adjust(self.index, 1 if delta > 0 else -1)
        event.accept()


class RoomHeader(QtWidgets.QWidget):
    """Page tabs on the left, output health on the right, one notice line under them."""

    def __init__(self, pages):
        super().__init__()
        self.pages = pages
        self.page = pages[0]
        self.items = []            # [(text, state)] state: ok / warn / bad / dim
        self.notice = ("", "dim", 0.0)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_state(self, page, items):
        if (page, items) != (self.page, self.items):
            self.page, self.items = page, items
            self.update()

    def say(self, text, state="dim"):
        self.notice = (text, state, time.monotonic())
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        s = style.s
        style.fill(p, self.rect(), "BG")
        top_h = s(30)
        x = s(16)
        seg_font = style.font(10.5, 700, 0.08)
        for page in self.pages:
            label = page.upper()
            w = QtGui.QFontMetrics(seg_font).horizontalAdvance(label) + s(14)
            rect = QtCore.QRectF(x, (top_h - s(20)) / 2 + s(2), w, s(20))
            current = page == self.page
            style.fill(p, rect, "B_GREEN" if current else "CELL")
            style.text(p, rect, label, "BG" if current else "DIM",
                       style.font(10.5, 800 if current else 600, 0.08),
                       QtCore.Qt.AlignmentFlag.AlignCenter)
            x += w + s(2)
        colours = {"ok": "B_GREEN", "warn": "RESERVED", "bad": "BAD", "dim": "DIM"}
        right = self.width() - s(16)
        val_font = style.font(11, 700, 0.04)
        for text, state in reversed(self.items):
            w = QtGui.QFontMetrics(val_font).horizontalAdvance(text.upper()) + s(26)
            if right - w < x + s(12):
                break
            style.fill(p, QtCore.QRectF(right - w, (top_h - s(8)) / 2 + s(2), s(8), s(8)), colours[state])
            style.text(p, QtCore.QRectF(right - w + s(14), 0, w - s(14), top_h + s(4)), text.upper(),
                       "INK" if state != "dim" else "DIM", val_font)
            right -= w
        text, state, at = self.notice
        line = QtCore.QRectF(s(16), top_h + s(4), self.width() - s(32), self.height() - top_h - s(6))
        if text and time.monotonic() - at < 8:
            style.fill(p, QtCore.QRectF(line.x(), line.center().y() - s(4), s(8), s(8)), colours[state])
            style.text_fit(p, line.adjusted(s(14), 0, 0, 0), text.upper(), "INK", 11, 700, 0.04, floor=0.8)
        style.fill(p, QtCore.QRectF(0, self.height() - s(2), self.width(), s(2)), "RULE")


class PatchMap(QtWidgets.QWidget):
    """The 512-channel universe as 16 rows of 32 slots: each fixture's footprint in its own colour,
    the selected one outlined, overlaps in red."""

    def __init__(self):
        super().__init__()
        self.fixtures = []          # [(name, start, count, colour)]
        self.selected = None
        self.setMinimumHeight(140)

    def set_patch(self, fixtures, selected):
        self.fixtures, self.selected = fixtures, selected
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        s = style.s
        style.fill(p, self.rect(), "BG")
        cols, rows = 32, 16
        gap = 1
        area = QtCore.QRectF(self.rect()).adjusted(s(4), s(4), -s(4), -s(4))
        cw = (area.width() - (cols - 1) * gap) / cols
        ch = (area.height() - (rows - 1) * gap) / rows
        owner = {}
        for i, (name, start, count, colour) in enumerate(self.fixtures):
            for slot in range(start, min(513, start + count)):
                owner.setdefault(slot, []).append(i)
        for slot in range(1, 513):
            r, c = divmod(slot - 1, cols)
            rect = QtCore.QRectF(area.x() + c * (cw + gap), area.y() + r * (ch + gap), cw, ch)
            who = owner.get(slot)
            if not who:
                style.fill(p, rect, "CELL")
            elif len(who) > 1:
                style.fill(p, rect, "BAD")
            else:
                colour = QtGui.QColor(self.fixtures[who[0]][3])
                style.fill(p, rect, colour if who[0] == self.selected else style.blend(colour, style.COLOR["BG"], 0.45))
            if who and self.selected in who and (slot == 1 or self.selected not in owner.get(slot - 1, [])):
                style.text(p, rect.adjusted(1, 0, cw * 4, 0), str(slot), "BG", style.font(9, 800))

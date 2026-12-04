"""Temporary individual-strip output override, shared by preview and USB commands."""
import numpy as np
from pyqtgraph.Qt import QtCore, QtWidgets
import layout as layouts

COLORS = {"Red": (255, 0, 0), "Green": (0, 255, 0), "Blue": (0, 0, 255),
          "White": (255, 255, 255)}


class StripTester(QtWidgets.QGroupBox):
    def __init__(self, get_layout, send, parent=None):
        super().__init__("Strip troubleshooting", parent)
        self.get_layout, self.send = get_layout, send
        self.active = False
        form = QtWidgets.QFormLayout(self)
        self.strip = QtWidgets.QComboBox()
        self.color = QtWidgets.QComboBox()
        self.color.addItems(COLORS)
        self.level = QtWidgets.QSpinBox()
        self.level.setRange(1, 25)
        self.level.setValue(10)
        self.level.setSuffix(" %")
        self.status = QtWidgets.QLabel("Off · normal effect", wordWrap=True)
        form.addRow("Strip (left → right)", self.strip)
        form.addRow("Test color", self.color)
        form.addRow("Test brightness", self.level)
        row = QtWidgets.QHBoxLayout()
        start = QtWidgets.QPushButton("Light selected strip")
        stop = QtWidgets.QPushButton("Stop / normal effect")
        start.clicked.connect(self.start)
        stop.clicked.connect(self.stop)
        row.addWidget(start)
        row.addWidget(stop)
        form.addRow(row)
        form.addRow(self.status)
        self.timer = QtCore.QTimer(self, interval=500)
        self.timer.timeout.connect(self.refresh)
        for signal in (self.strip.currentIndexChanged, self.color.currentIndexChanged, self.level.valueChanged):
            signal.connect(lambda *_: self.refresh() if self.active else None)
        self.reload_layout()

    def reload_layout(self):
        self.stop()
        count = int(self.get_layout()["strip_count"])
        self.strip.clear()
        self.strip.addItems([f"Strip {i+1}" for i in range(count)])

    def wiring_strip(self):
        count = int(self.get_layout()["strip_count"])
        index = max(0, self.strip.currentIndex())
        return count-1-index if self.get_layout().get("reverse_strips", False) else index

    def start(self):
        self.active = True
        self.refresh()
        if self.active:
            self.timer.start()

    def stop(self):
        if self.active:
            self.send("striptest off")
        self.active = False
        self.timer.stop()
        self.status.setText("Off · normal effect")

    def refresh(self):
        if not self.active:
            return
        r, g, b = COLORS[self.color.currentText()]
        command = f"striptest {self.wiring_strip()} {r} {g} {b} {self.level.value()}"
        ok, message = self.send(command)
        if not ok:
            self.stop()
        self.status.setText(message)

    def preview(self, frame):
        if not self.active:
            return frame
        result = np.zeros_like(frame)
        length = layouts.leds_per_strip(self.get_layout())
        start = self.wiring_strip()*length
        color = np.asarray(COLORS[self.color.currentText()], dtype=np.uint16)*self.level.value()//100
        result[start:start+length] = color
        return result

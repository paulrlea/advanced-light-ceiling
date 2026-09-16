"""Qt display probe: paints a moving bar, reports full-window and partial repaint rates."""
import sys, time
from PySide6 import QtCore, QtGui, QtWidgets

DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 8.0

class Panel(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.full = 0
        self.part = 0
        self.t0 = time.monotonic()
        self.phase = 0
        self.mode = "full"
        self.timer = QtCore.QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(0)
    def tick(self):
        now = time.monotonic() - self.t0
        if self.mode == "full" and now > DUR / 2:
            self.mode = "part"; self.t_switch = now
        if now > DUR:
            full_fps = self.full / (DUR / 2); part_fps = self.part / (DUR - self.t_switch)
            print(f"platform={QtGui.QGuiApplication.platformName()} size={self.width()}x{self.height()}")
            print(f"full-window repaints/s: {full_fps:.1f}")
            print(f"small-area repaints/s : {part_fps:.1f}")
            QtWidgets.QApplication.quit(); return
        self.phase = (self.phase + 4) % max(1, self.width())
        if self.mode == "full":
            self.update()
        else:
            self.update(QtCore.QRect(self.phase, self.height() // 2, 220, 80))
    def paintEvent(self, e):
        if self.mode == "full":
            self.full += 1
        else:
            self.part += 1
        p = QtGui.QPainter(self)
        p.fillRect(e.rect(), QtGui.QColor(16, 16, 20))
        p.fillRect(self.phase, self.height() // 2, 200, 60, QtGui.QColor(40, 200, 255))
        p.setPen(QtGui.QColor(230, 230, 230))
        f = p.font(); f.setPointSize(28); p.setFont(f)
        p.drawText(60, 120, f"LightCeiling panel probe - {self.mode} repaints")
        p.drawText(60, 180, f"{self.width()}x{self.height()}  {QtGui.QGuiApplication.platformName()}")

app = QtWidgets.QApplication(sys.argv)
w = Panel(); w.showFullScreen()
app.exec()

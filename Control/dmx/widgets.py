"""DMX cells drawn with the ceiling panel's shared design tokens and type."""
from PySide6 import QtCore, QtGui, QtWidgets
import ui as style


class PadTile(QtWidgets.QPushButton):
    def __init__(self, bank, index):
        super().__init__()
        self.bank, self.index = bank, index
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self.setMinimumSize(90, 64)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        style.fill(p, self.rect(), 'CELL_HOT' if self.isDown() else 'CELL')
        p.setPen(style.COLOR['RULE'])
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        accent = 'A_RED' if self.bank == 'A' else 'B_GREEN'
        style.fill(p, QtCore.QRectF(0, 0, 3, self.height()), accent)
        style.text(p, QtCore.QRectF(12, 6, self.width()-24, 20),
                   f'{self.bank}{self.index+1}', accent, style.font(11, 700))
        label = self.text().partition('\n')[2]
        style.text_fit(p, QtCore.QRectF(12, 28, self.width()-24, self.height()-32),
                       label or '—', 'INK' if label else 'EMPTY', 14.5, 600)


class KnobTile(QtWidgets.QWidget):
    def __init__(self, index, adjust):
        super().__init__()
        self.index, self.adjust = index, adjust
        self.caption = ''
        self.fraction = 0.0
        self.setMinimumSize(120, 130)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self.setToolTip('Click left/right to decrease/increase; scroll to adjust')

    def setText(self, caption):
        if caption != self.caption:
            self.caption = caption
            self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        style.fill(p, self.rect(), 'CELL')
        p.setPen(style.COLOR['RULE'])
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        title, _, value = self.caption.partition('\n')
        name = title.partition('  ')[2]
        style.text(p, QtCore.QRectF(14, 12, 30, 20), f'K{self.index+1}', 'DIM', style.font(10,700))
        style.text_fit(p, QtCore.QRectF(44, 12, self.width()-54, 20), name or '—', 'INK', 12.5,600)
        ring = QtCore.QRectF(18, 54, 40, 40)
        p.setPen(QtGui.QPen(style.COLOR['TRACK'],4))
        p.drawEllipse(ring)
        if value:
            p.setPen(QtGui.QPen(style.COLOR['RING'],4))
            p.drawArc(ring,90*16,-int(360*16*self.fraction))
        style.text_fit(p,QtCore.QRectF(70,50,self.width()-82,48), value or '—','INK',28,800)
        style.text(p,QtCore.QRectF(16,self.height()-32,self.width()-32,22),
                   '−                         + ' if name else 'UNASSIGNED','DESC',style.font(11))

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.adjust(self.index, -1 if event.position().x() < self.width()/2 else 1)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.adjust(self.index, 1 if delta > 0 else -1)
        event.accept()

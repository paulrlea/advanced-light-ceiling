"""Check embedded DMX page lifecycle without opening hardware."""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import sys, pathlib, tempfile
sys.path[:0] = ['Control/panel', 'Control']
from PySide6 import QtWidgets, QtGui
from ui import PanelWindow
from model import Model
from link import NullLink
from dmx.ui import RoomDialog
from midi_in import Wheel
app = QtWidgets.QApplication([])
if pathlib.Path("C:/Windows/Fonts/segoeui.ttf").exists():
    QtGui.QFontDatabase.addApplicationFont("C:/Windows/Fonts/segoeui.ttf")
with tempfile.TemporaryDirectory(dir='sim/build') as temp:
    link = NullLink()
    model = Model(link=link, preset_dir=temp)
    window = PanelWindow(model, link)
    room = RoomDialog(model, link, pathlib.Path(temp)/'dmx.json', 'preview', window, adapter_serial='AL9IL41C')
    room.hide()
    window.resize(1280,720)
    window.show()
    app.processEvents()
    assert not room.isWindow() and not room.isVisible()
    room.midi_toggle.setChecked(True)
    app.processEvents()
    assert room.isVisible() and room.midi_enabled
    room.tick()
    for size in ((1280,720), (1024,768)):
        window.resize(*size)
        app.processEvents()
        assert room.geometry().bottom() == window.height()-1
        for page in ('Room', 'Manual Aim', 'Fixture setup'):
            room.midi_page.setCurrentText(page)
            app.processEvents()
            assert room.width() <= window.width()
            window.grab().save(f'sim/build/integrated-dmx-{size[0]}-{page.replace(" ", "-")}.png')
    room.midi_page.setCurrentText('Manual Aim')
    room.apply_midi(Wheel('pitch', 0.5))
    room.hide()
    assert not room.midi_enabled
    room.midi_toggle.setChecked(True)
    assert room.isVisible()
    room.screen_pad('A',7)
    assert not room.midi_enabled and not room.isVisible()
    room.apply_setup()
    assert room.runtime.adapter_serial == "AL9IL41C"
    room.shutdown()
    window.close()
print('PASS: embedded page, resize, all page layouts, MIDI entry and return to ceiling')

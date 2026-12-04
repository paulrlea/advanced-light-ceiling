import os,sys,tempfile,pathlib
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path[:0]=['Control','Control/panel']
from PySide6 import QtWidgets,QtGui
from dmx.ui import RoomDialog
from model import Model
from midi_in import Pad,Knob
app=QtWidgets.QApplication([])
fid=QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/segoeui.ttf')
app.setFont(QtGui.QFont('Segoe UI',10))
class Link:
    on_dmx=None
with tempfile.TemporaryDirectory(dir='sim/build') as temp:
    room=RoomDialog(Model(preset_dir=temp),Link(),pathlib.Path(temp)/'dmx.json','preview')
    room.resize(1280,720)
    room.show()
    app.processEvents()
    room.midi_toggle.setChecked(True)
    room.midi_page.setCurrentText('Laser')
    room.apply_midi(Knob(2,3))
    assert room.runtime.snapshot()['settings']['laser_pattern']==3
    room.apply_midi(Pad('B',7,True))
    assert room.midi_page.currentText()=='Laser motion'
    room.apply_midi(Knob(1,2))
    assert room.runtime.snapshot()['settings']['laser_x']==66
    room.midi_page.setCurrentText('Scenes')
    room.apply_midi(Pad('B',4,True))
    assert 'Controller slot 1' in room.config['scenes']
    room.midi_page.setCurrentText('Fixture setup')
    room.apply_midi(Knob(0,1))
    assert room.fixture.currentIndex()==1
    room.apply_midi(Knob(1,1))
    room.apply_midi(Knob(2,1))
    room.midi_page.setCurrentText('Room')
    app.processEvents()
    room.grab().save('sim/build/potato-fixtures.png')
    room.shutdown()
print('PASS: laser knobs, page navigation, scene saving, fixture selection/editing, 720p rendering')

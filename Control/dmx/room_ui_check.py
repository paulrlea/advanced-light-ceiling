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
    room.store_fields()
    assert room.config['fixtures'][1]['address']==9   # K3 moved PAR 2 (now overlapping PAR 3)
    room.apply_midi(Knob(2,-1))
    # Patch: add a fixture of any profile at the first free address, from the MPK too.
    before=len(room.config['fixtures'])
    room.add_fixture('rgbw4')
    added=room.config['fixtures'][-1]
    assert added['kind']=='rgbw4' and added['address']==29 and added['enabled'], added
    room.apply_midi(Pad('B',2,True))            # B3: another of the selected type
    assert room.config['fixtures'][-1]['address']==33
    room.apply_midi(Pad('B',3,True))            # B4: remove it again
    assert len(room.config['fixtures'])==before+1
    room.apply_midi(Pad('B',1,True))            # B2: apply and save
    assert len(room.runtime.engine.config['fixtures'])==before+1
    room.config['fixtures'][-1]['address']=1    # an overlap is reported inline, not in a modal box
    room.edit_index=None
    room.apply_setup()
    assert 'overlaps' in room.header.notice[0], room.header.notice
    room.midi_page.setCurrentText('Fixture setup')
    app.processEvents()
    room.grab().save('sim/build/potato-patch.png')
    room.midi_page.setCurrentText('Room')
    app.processEvents()
    room.grab().save('sim/build/potato-fixtures.png')
    room.shutdown()
print('PASS: laser knobs, page navigation, scene saving, fixture selection/editing, patch add/remove/overlap, 720p rendering')

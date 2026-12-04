"""Offscreen DMX control-page and MIDI routing checks; no lighting hardware."""
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"Control"), str(ROOT/"Control/panel")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets
from dmx.ui import RoomDialog
from dmx.config import default_config, save
from link import NullLink
from model import Model
from midi_in import Decoder, Wheel, Knob, Pad, Disconnected, load_preset
from midi_router import ModeRouter
import mido

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class MidiDmxChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = pathlib.Path(self.tmp.name)/"dmx.json"
        config = default_config()
        for f in config["fixtures"]:
            f["enabled"] = True
        save(path, config)
        self.model = Model(link=NullLink(), preset_dir=self.tmp.name)
        self.room = RoomDialog(self.model, self.model.link, path, "preview")
        self.room.midi_toggle.setChecked(True)

    def tearDown(self):
        self.room.shutdown()
        self.room.close()
        self.tmp.cleanup()

    def test_pages_colors_and_master(self):
        room = self.room
        for page in ("Room", "Color", "Movement", "Scenes", "Manual Aim"):
            room.midi_page.setCurrentText(page)
            before = room.runtime.snapshot()["settings"]["master"]
            room.apply_midi(Knob(0, 1))
            self.assertGreater(room.runtime.snapshot()["settings"]["master"], before)
        room.midi_page.setCurrentText("Color")
        room.apply_midi(Knob(2, 1))
        s = room.runtime.snapshot()["settings"]
        self.assertFalse(s["follow"])
        self.assertAlmostEqual(s["color"][1], 0.26)
        room.apply_midi(Pad("B", 0, True))
        self.assertTrue(room.runtime.snapshot()["settings"]["follow"])
        room.apply_midi(Pad("B", 7, True))
        self.assertEqual(room.midi_page.currentText(), "Movement")

    def test_manual_wheels_do_not_change_ceiling_and_stop_on_exit(self):
        room = self.room
        room.midi_page.setCurrentText("Manual Aim")
        room.apply_midi(Pad("B", 0, True))
        self.assertEqual(room.runtime.engine.manual_selection, "1")
        brightness = self.model.setting("brightness", "global").value
        effect = self.model.effect_index
        decoder = Decoder(load_preset("mk4"))
        for msg in (mido.Message("pitchwheel", pitch=8191),
                    mido.Message("control_change", control=1, value=127)):
            for event in decoder.decode(msg):
                room.apply_midi(event)
        self.assertEqual(room.runtime.engine.manual_pan, 1)
        left, right = room.runtime.engine.config["fixtures"][-2:]
        settings = room.runtime.snapshot()["settings"]
        self.assertAlmostEqual(settings["manual_positions"][left["name"]][1], left["tilt_min"])
        self.assertAlmostEqual(settings["manual_positions"][right["name"]][1], 0.5)
        room.apply_midi(Pad("B", 3, True))  # Fine aim should still set the full wheel target.
        for event in decoder.decode(mido.Message("control_change", control=1, value=0)):
            room.apply_midi(event)
        target = room.runtime.snapshot()["settings"]["manual_positions"][left["name"]][1]
        self.assertAlmostEqual(target, left["tilt_max"])
        self.assertEqual(self.model.setting("brightness", "global").value, brightness)
        self.assertEqual(self.model.effect_index, effect)
        room.apply_midi(Disconnected())
        self.assertEqual(room.runtime.engine.manual_pan, 0)
        room.apply_midi(Wheel("pitch", 1))
        room.midi_toggle.setChecked(False)
        self.assertEqual(room.runtime.engine.manual_pan, 0)
        self.assertTrue(room.runtime.snapshot()["enabled"])

    def test_scene_pad_recall_and_resume(self):
        room = self.room
        room.runtime.update(dict(master=0.37, movement="Sweep"))
        with patch.object(QtWidgets.QInputDialog, "getText", return_value=("Test", True)):
            room.save_scene()
        room.midi_page.setCurrentText("Manual Aim")
        room.apply_midi(Pad("B", 4, True))
        self.assertEqual(room.runtime.snapshot()["settings"]["movement"], "Sweep")
        room.runtime.update(dict(master=0.9))
        room.midi_page.setCurrentText("Scenes")
        room.apply_midi(Pad("B", 0, True))
        self.assertAlmostEqual(room.runtime.snapshot()["settings"]["master"], 0.37)

    def test_mode_chord_preserves_single_pad_and_releases(self):
        mode = [False]
        ceiling, dmx = [], []
        router = ModeRouter(lambda: mode[0], lambda: mode.__setitem__(0, not mode[0]), ceiling.append, dmx.append)
        router.send(Pad("B", 6, True))
        router.send(Pad("B", 7, True))
        router.send(Pad("B", 6, False))
        router.send(Pad("B", 7, False))
        self.assertTrue(mode[0])
        self.assertEqual(ceiling+dmx, [])
        router.send(Pad("B", 7, True))
        router.send(Pad("B", 7, False))
        self.assertEqual(dmx, [Pad("B", 7, True), Pad("B", 7, False)])
        router.send(Pad("A", 4, True))
        router.send(Disconnected())
        self.assertIsInstance(dmx[-1], Disconnected)

    def test_disconnect_cancels_holds_without_saving_and_mk3_returns(self):
        from midi_in import Joy
        model = self.model
        model.apply(Pad("B", 4, True))
        model._pad_down_at[("B", 4)] -= 2
        model.apply(Pad("A", 4, True))
        model.apply(Disconnected())
        self.assertFalse(model.pads_down)
        self.assertFalse(model.strobing)
        self.assertEqual(list(pathlib.Path(self.tmp.name).glob("*.preset.json")), [])
        events, mode = [], [True]
        router = ModeRouter(lambda: mode[0], lambda: None, events.append, lambda event: None)
        mode[0] = False
        router.send(Joy("right", 1))
        self.assertEqual(events, [Joy("right", 1)])


if __name__ == "__main__":
    unittest.main()

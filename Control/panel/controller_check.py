"""Controller-preset regression checks; no MIDI device or lights are opened."""
import tempfile
import unittest
from unittest.mock import patch

import mido

from link import NullLink
from midi_in import Decoder, Wheel, Knob, MidiInput, Pad, load_map, load_preset
from model import Model


class ControllerChecks(unittest.TestCase):
    def test_original_preset_unchanged(self):
        self.assertEqual(load_map(), load_preset("mk3"))
        decoder = Decoder(load_preset("mk3"))
        self.assertEqual(decoder.decode(mido.Message("control_change", control=16, value=127)),
                         [Knob(0, -1)])
        self.assertEqual(decoder.decode(mido.Message("pitchwheel", pitch=8191)), [])

    def test_pitch_is_manual_aim_input_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Model(link=NullLink(), preset_dir=tmp)
            decoder = Decoder(load_preset("mk4"))
            brightness = model.setting("brightness", "global")
            brightness.value = 0.25

            def feed(pitch):
                for event in decoder.decode(mido.Message("pitchwheel", pitch=pitch)):
                    model.apply(event)

            feed(8191)
            self.assertAlmostEqual(brightness.value, 0.25)
            feed(-8192)  # crossing centre without an intermediate zero message
            self.assertAlmostEqual(brightness.value, 0.25)
            feed(0)
            self.assertAlmostEqual(brightness.value, 0.25)
            feed(300)
            self.assertAlmostEqual(brightness.value, 0.25)
            self.assertEqual(decoder.decode(mido.Message("pitchwheel", channel=9, pitch=8191)), [])
            self.assertEqual(decoder.decode(mido.Message("pitchwheel", pitch=8191)), [Wheel("pitch", 1)])
            self.assertEqual(decoder.decode(mido.Message("pitchwheel", pitch=-8192)), [Wheel("pitch", -1)])

    def test_modulation_wheel_never_selects_ceiling_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Model(link=NullLink(), preset_dir=tmp)
            model.select_effect(2)
            decoder = Decoder(load_preset("mk4"))

            def feed(value):
                for event in decoder.decode(mido.Message("control_change", control=1, value=value)):
                    model.apply(event)

            feed(127)
            self.assertEqual(model.effect_index, 2)
            feed(64)
            feed(127)
            feed(120)
            feed(0)
            self.assertEqual(model.effect_index, 2)
            feed(64)
            feed(0)
            self.assertEqual(model.effect_index, 2)
            feed(64)
            feed(0)
            self.assertEqual(model.effect_index, 2)
            self.assertEqual(decoder.decode(mido.Message("control_change", control=1, value=127)),
                             [Wheel("modulation", 1)])

    def test_iv_knobs_and_both_pad_banks(self):
        decoder = Decoder(load_preset("mk4"))
        for i in range(8):
            for value, delta in ((1, 1), (127, -1), (2, 2), (126, -2)):
                self.assertEqual(decoder.decode(mido.Message("control_change", control=16+i, value=value)),
                                 [Knob(i, delta)])
            for bank, base in (("A", 16), ("B", 32)):
                self.assertEqual(decoder.decode(mido.Message("note_on", channel=9, note=base+i, velocity=90)),
                                 [Pad(bank, i, True, 90)])
                self.assertEqual(decoder.decode(mido.Message("note_off", channel=9, note=base+i)),
                                 [Pad(bank, i, False, 0)])

    def test_main_port_selection_and_exact_override(self):
        names = ["MPK mini IV DAW", "MIDIIN2 (MPK mini IV)", "MPK mini IV 0"]
        reader = MidiInput(lambda event: None, mapping=load_preset("mk4"))
        with patch("mido.get_input_names", return_value=names), patch("mido.open_input") as opened:
            self.assertTrue(reader._open())
            opened.assert_called_once_with("MPK mini IV 0")
            self.assertTrue(reader._open())
            reader.port_name = "MPK mini IV"
            self.assertFalse(reader._open())  # do not accidentally choose a similarly named port
            reader.port_name = "MPK mini IV 0"
            self.assertTrue(reader._open())


if __name__ == "__main__":
    unittest.main()

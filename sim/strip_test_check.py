"""Offscreen strip diagnostics checks. No serial ports or lighting devices are opened."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
import numpy as np
from pyqtgraph.Qt import QtWidgets
from strip_test import StripTester
from simulator import Simulator
from ceiling_link import CeilingLink
from link import Outbox

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class StripChecks(unittest.TestCase):
    def setUp(self):
        self.layout = dict(strip_count=10, strip_length_m=2, leds_per_m=30,
                           reverse_strips=True, outputs=5)
        self.sent = []
        self.widget = StripTester(lambda: self.layout,
                                  lambda command: (self.sent.append(command) or True, "testing"))

    def tearDown(self):
        self.widget.stop()
        self.widget.close()

    def test_each_physical_strip_and_rgb_mask(self):
        original = np.full((600, 3), 123, dtype=np.float32)
        for position in range(10):
            self.widget.strip.setCurrentIndex(position)
            self.widget.start()
            index = 9-position
            self.assertEqual(self.sent[-1], f"striptest {index} 255 0 0 10")
            actual = self.widget.preview(original)
            expected = np.zeros_like(original)
            expected[index*60:(index+1)*60, 0] = 25
            np.testing.assert_array_equal(actual, expected)
        np.testing.assert_array_equal(original, np.full((600, 3), 123))
        self.widget.stop()
        self.assertIs(self.widget.preview(original), original)
        self.assertEqual(self.sent[-1], "striptest off")

    def test_color_limit_layout_change_and_send_failure(self):
        self.widget.color.setCurrentText("White")
        self.widget.level.setValue(100)
        self.widget.start()
        self.assertEqual(self.sent[-1], "striptest 9 255 255 255 25")
        self.assertEqual(self.widget.preview(np.zeros((600, 3))).max(), 63)
        self.layout["strip_count"] = 8
        self.widget.reload_layout()
        self.assertFalse(self.widget.active)
        self.assertEqual(self.widget.strip.count(), 8)
        self.widget.send = lambda command: (False, "not connected")
        self.widget.start()
        self.assertFalse(self.widget.active)
        self.assertFalse(self.widget.timer.isActive())

    def test_live_capability_and_layout_guard(self):
        target = SimpleNamespace(layout=self.layout, ceiling=None, strip_tester=self.widget)
        self.assertTrue(Simulator._send_strip_test(target, "striptest 9 255 0 0 10")[0])
        info = dict(striptest="1", strips="10", leds_per_strip="60", outputs="5", reverse_strips="1")
        command = Mock()
        target.ceiling = SimpleNamespace(device={"info": info}, connected=True, command=command)
        self.assertTrue(Simulator._send_strip_test(target, "striptest 9 255 0 0 10")[0])
        command.assert_called_once()
        info["strips"] = "8"
        self.assertFalse(Simulator._send_strip_test(target, "striptest 9 255 0 0 10")[0])
        info.pop("striptest")
        self.assertFalse(Simulator._send_strip_test(target, "striptest 9 255 0 0 10")[0])
        self.assertTrue(Simulator._send_strip_test(target, "striptest off")[0])

    def test_unsent_diagnostics_are_replaced_by_stop(self):
        link = SimpleNamespace(outbox=Outbox())
        CeilingLink.command(link, "striptest 0 255 0 0 10")
        CeilingLink.command(link, "striptest 9 255 0 0 10")
        CeilingLink.command(link, "striptest off")
        self.assertEqual(link.outbox.take(), ["striptest off"])


if __name__ == "__main__":
    unittest.main()

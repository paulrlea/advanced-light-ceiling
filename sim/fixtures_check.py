"""Offscreen fixture-map checks; no hardware or native compiler required."""
import json
import os
import pathlib
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from pyqtgraph.Qt import QtWidgets, QtGui, QtCore
from PySide6.QtTest import QTest
from fixtures import FixtureMap, placement, hit_point, validate_map, decode
from dmx.config import default_config


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        if os.name == "nt":
            fid = QtGui.QFontDatabase.addApplicationFont("C:/Windows/Fonts/segoeui.ttf")
            families = QtGui.QFontDatabase.applicationFontFamilies(fid)
            if families:
                cls.app.setFont(QtGui.QFont(families[0], 10))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).parent/"build")
        self.widget = FixtureMap((366, 366), pathlib.Path(self.tmp.name)/"map.json")
        self.widget.resize(1100, 780)
        self.widget.show()
        self.app.processEvents()

    def test_laser_controls(self):
        self.assertIn("Wall laser", [self.widget.selection.itemText(i)
                      for i in range(self.widget.selection.count())])
        self.widget.laser_controls["laser_pattern"].setValue(42)
        self.widget.laser_controls["laser_x"].setValue(85)
        self.advance(1)
        self.assertEqual(self.widget.frame[204], 42)
        self.assertEqual(self.widget.frame[212], 85)
        self.widget.grab().save(str(pathlib.Path(__file__).parent/"build"/"laser-controls.png"))

    def tearDown(self):
        self.widget.close()
        self.widget.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()

    def advance(self, now):
        seq = int(now*100)
        line = f"# dmx 1 test {seq*10} {seq} {int(now*2)} 0.01 0.5 1 0.2 0.1 0 1 1"
        image = np.zeros((100, 100, 3), dtype=np.uint8)
        image[:, 10:90:10, 1] = 160
        self.widget.advance(line, image, (50, 50, 266, 266), (366, 366), now)

    def test_ray_geometry_and_decoder(self):
        f = default_config()["fixtures"][4]
        pose = placement(4, f, 366, 366)
        pose.update(x=183, y=183, height=100, pitch=45, yaw=0)
        point, length = hit_point(pose, 0.5, 0.5, (366, 366))
        self.assertAlmostEqual(point[0], 183)
        self.assertAlmostEqual(point[1], 283)
        self.assertAlmostEqual(point[2], 0)
        pose["pitch"] = 0
        point, _ = hit_point(pose, 0.5, 0.5, (366, 366))
        self.assertAlmostEqual(point[1], 366)
        pose["y"] = 366
        point, length = hit_point(pose, 0.5, 0.5, (366, 366))
        self.assertEqual(length, 0)
        frame = bytearray(512)
        frame[101] = 255
        frame[105:109] = bytes([128, 0, 64, 0])
        level, color, pan, tilt = decode(f, frame)
        self.assertEqual(level, 1)
        self.assertAlmostEqual(pan, 32768/65535)
        self.assertAlmostEqual(tilt, 16384/65535)

    def test_drag_save_load_and_validation(self):
        canvas = self.widget.canvas
        pose = self.widget.current_pose()
        start = canvas.point(pose["x"], pose["y"]).toPoint()
        end = canvas.point(140, 170).toPoint()
        QTest.mousePress(canvas, QtCore.Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(canvas, end)
        QTest.mouseRelease(canvas, QtCore.Qt.MouseButton.LeftButton, pos=end)
        self.assertAlmostEqual(pose["x"], 140, delta=2)
        self.assertAlmostEqual(pose["y"], 170, delta=2)
        self.widget.save_map()
        pose["x"] = 0
        self.widget.read_map(self.widget.path)
        self.assertAlmostEqual(self.widget.current_pose()["x"], 140, delta=2)
        bad = json.loads(self.widget.path.read_text())
        next(iter(bad["placements"].values()))["height"] = float("nan")
        with self.assertRaises(ValueError):
            validate_map(bad)

    def test_live_local_motion_blackout_and_render(self):
        positions = set()
        for i in range(1, 100):
            self.advance(i/30)
            positions.add(self.widget.frame[105:109])
        self.assertGreater(len(positions), 30)
        self.assertTrue(self.widget.trails)
        self.app.processEvents()
        self.widget.grab().save(str(pathlib.Path(__file__).parent/"build/fixture-map.png"))
        self.widget.blackout.setChecked(True)
        self.advance(4)
        self.assertEqual(self.widget.frame[0], 0)
        self.assertEqual(self.widget.frame[101], 0)
        self.assertFalse(self.widget.trails)

    def test_kick_step_controls_and_preview(self):
        self.widget.motion.setCurrentText("Kick step")
        self.assertTrue(self.widget.step.isVisible())
        self.assertFalse(self.widget.period.isVisible())
        self.widget.step.setValue(8)
        self.assertEqual(self.widget.engine.settings["kick_step"], 0.08)
        self.advance(1)
        start = self.widget.frame[105:109]
        self.advance(1.1)
        self.assertEqual(self.widget.frame[105:109], start)
        self.advance(1.5)
        self.assertNotEqual(self.widget.frame[105:109], start)
        self.widget.motion.setCurrentText("Sweep")
        self.assertFalse(self.widget.step.isVisible())
        self.assertTrue(self.widget.period.isVisible())

    def test_panel_frame_bridge_stale_and_local_override(self):
        config = default_config()
        config["fixtures"][0]["address"] = 40
        frame = bytearray(512)
        frame[39:43] = bytes([200, 255, 0, 0])
        payload = json.dumps(dict(config=config, frame=list(frame)))
        self.widget.receive(payload, now=10)
        self.advance(10.1)
        self.assertTrue(self.widget.remote_mode)
        self.assertEqual(self.widget.frame[39], 200)
        self.assertFalse(self.widget.scene.isEnabled())
        self.advance(11.2)
        self.assertEqual(self.widget.frame[39], 0)
        self.widget.use_local()
        self.widget.receive(payload, now=12)
        self.advance(12.1)
        self.assertFalse(self.widget.remote_mode)
        self.assertEqual(self.widget.config["fixtures"][0]["address"], 1)
        self.assertTrue(self.widget.scene.isEnabled())
        with self.assertRaises(ValueError):
            self.widget.receive(json.dumps(dict(config=config, frame=[256]*512)))


if __name__ == "__main__":
    pathlib.Path(__file__).parent.joinpath("build").mkdir(exist_ok=True)
    unittest.main()

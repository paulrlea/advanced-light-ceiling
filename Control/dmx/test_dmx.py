"""Run: python -m unittest discover -s Control/dmx -p test_dmx.py"""
import copy
import pathlib
import sys
import tempfile
import time
import unittest
from unittest.mock import patch as mock_patch
import types
import heapq

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from dmx.config import default_config, validate, save, load
from dmx.engine import Engine, Cue
from dmx.runtime import Runtime


def cue(ms=1000, seq=1, hits=0, age=999, session="abc"):
    return f"# dmx 1 {session} {ms} {seq} {hits} {age} 0.5 1 0 0 0 10 1"


class DmxTests(unittest.TestCase):
    def test_manual_capture_selection_release_and_limits(self):
        e = self.step_engine()
        e.update(dict(movement="Sweep", size=0.6))
        e.render(1)
        e.render(1.1)
        before = copy.deepcopy(e.positions)
        e.update(dict(movement="Manual"))
        e.render(1.2)
        self.assertEqual(e.positions, before)
        e.aim(selection="1", pan=1)
        e.render(1.3)
        self.assertAlmostEqual(e.positions[4][0] - before[4][0], 0.02)
        self.assertEqual(e.positions[5], before[5])
        e.aim(pan=0)
        held = copy.deepcopy(e.positions)
        e.render(1.4)
        self.assertEqual(e.positions, held)
        e.aim(selection="both", pan=1, tilt=1)
        for n in range(100):
            e.render(1.5+n*0.1)
        for i in (4, 5):
            f = e.config["fixtures"][i]
            self.assertAlmostEqual(e.positions[i][0], f["pan_max"])
            self.assertAlmostEqual(e.positions[i][1], f["tilt_max"])
        e.update(dict(blackout=True))
        e.render(12)
        self.assertEqual(e.manual_pan, 0)

    def test_manual_inversion_fine_and_scene_targets(self):
        e = self.step_engine()
        e.config["fixtures"][4]["pan_invert"] = True
        e.config["fixtures"][4]["tilt_invert"] = True
        e.render(1)
        e.update(dict(movement="Manual"))
        before = copy.deepcopy(e.positions)
        e.aim(selection="1", pan=1, tilt=1, fine=True)
        e.render(1.1)
        self.assertLess(e.positions[4][0], before[4][0])
        self.assertLess(e.positions[4][1], before[4][1])
        self.assertLessEqual(abs(e.positions[4][0]-before[4][0]), 0.00101)
        saved = copy.deepcopy(e.settings)
        e.update(dict(movement="Hold"))
        e.update(saved)
        self.assertEqual(e.settings["manual_positions"], saved["manual_positions"])
        self.assertEqual(e.manual_pan, 0)
        with self.assertRaises(ValueError):
            e.update(dict(manual_positions={"Scanner left": [float("nan"), 0.5]}))

    def test_laser_profile_and_blackout(self):
        from dmx.config import laser_fixture
        c = default_config()
        f = laser_fixture()
        f.update(enabled=True, trim=1)
        c["fixtures"].append(f)
        e = Engine(c)
        e.update(dict(follow=False, blackout=False, master=1, laser=1,
                      laser_pattern=23, laser_group=50, laser_x=70))
        frame = e.render(1)
        self.assertEqual(frame[200:216], bytes([255,15,0,50,23,0,2,128,0,0,0,0,70,64,0,0]))
        self.assertEqual(e.render(2, dark=True)[200], 0)
        e.update(dict(follow=True))
        self.assertEqual(e.render(3)[200], 0)
        e.update(dict(follow=False, movement="Kick step", size=1, kick_step=0.1))
        e.cue.feed(cue(), 4)
        before = e.render(4)[212]
        e.cue.feed(cue(ms=1100, seq=2, hits=1, age=0), 4.1)
        after = e.render(4.1)[212]
        self.assertGreater(after, before)
        self.assertEqual(e.render(4.2)[212], after)
        c["fixtures"][-1]["address"] = 500
        with self.assertRaises(ValueError): validate(c)
        with self.assertRaises(ValueError): e.update(dict(laser_x=128))


    def test_spatial_colors_distinct_brightness_once_and_legacy_fallback(self):
        config = default_config()
        from dmx.config import ROOM_CORNERS
        pars = [f for f in config["fixtures"] if "sample_row" in f]
        for f, (x, y) in zip(pars, ROOM_CORNERS):  # one corner point per PAR
            f.update(sample_row=False, sample_x=x, sample_y=y)
        e = Engine(config)
        e.update(dict(follow=True, blackout=False, master=1))
        base = cue().replace("# dmx 1", "# dmx 2")
        # Four different nearby rendered colors, followed by global master dimming.
        line = base.rsplit(" ", 1)[0] + " 0.5 1 0 0 0 1 0 0 0 1 0.5 0.5 0"
        self.assertTrue(e.cue.feed(line, 1))
        frame = e.render(1)
        self.assertEqual(frame[0], 128)
        self.assertEqual(frame[1:4], bytes([255, 0, 0]))
        self.assertEqual(frame[8:11], bytes([0, 255, 0]))
        self.assertEqual(frame[15:18], bytes([0, 0, 255]))
        self.assertEqual(frame[22:25], bytes([128, 128, 0]))
        self.assertFalse(e.cue.feed(line.replace("0.5 0.5 0", "nan 0.5 0"), 1.1))
        e.cue.feed(cue(1200, 2), 1.2)
        self.assertIsNone(e.cue.par_rgb)
        for i in range(20):
            frame = e.render(1.2+i*0.03)
        self.assertGreater(frame[8], 250)
        self.assertLess(frame[9], 2)

    def step_engine(self):
        cfg = default_config()
        for f in cfg["fixtures"]:
            f["enabled"] = True
        engine = Engine(cfg)
        engine.update(dict(movement="Kick step", size=1, follow=False, blackout=False))
        return engine

    def test_kick_step_moves_once_per_hit_then_holds(self):
        e = self.step_engine()
        def render(t, hits):
            e.cue.feed(cue(int(t*1000), int(t*1000)+1, hits, 0.01), t)
            return e.render(t)
        start = render(1, 100)
        self.assertEqual(render(1.1, 100)[105:109], start[105:109])
        render(1.2, 101)
        render(1.3, 101)
        settled = render(1.4, 101)
        left = int.from_bytes(settled[105:107], "big")/65535
        right = int.from_bytes(settled[114:116], "big")/65535
        self.assertAlmostEqual(left, 0.515, delta=1/65535)
        self.assertAlmostEqual(right, 0.485, delta=1/65535)
        for t in (1.5, 1.6, 1.7):
            self.assertEqual(render(t, 101)[105:109], settled[105:109])
        self.assertEqual(settled[107:109], start[107:109])  # keep tilt

    def test_kick_step_stale_reboot_blackout_and_counter_wrap(self):
        e = self.step_engine()
        e.cue.feed(cue(1000, 1, 0xffffffff, 0), 1)
        e.render(1)
        e.cue.feed(cue(1050, 2, 0, 0), 1.05)
        e.render(1.05)
        self.assertEqual(e.cue.kick_events, 1)
        frozen = e.render(2)[105:109]
        e.cue.feed(cue(2100, 3, 30, 0), 2.1)  # reconnect: missed hits are not replayed
        self.assertEqual(e.render(2.1)[105:109], frozen)
        e.cue.feed(cue(10, 1, 200, 0, "reboot"), 2.2)
        self.assertEqual(e.render(2.2)[105:109], frozen)
        e.cue.feed(cue(20, 2, 201, 0, "reboot"), 2.3)
        self.assertEqual(e.render(2.3, dark=True)[105:109], frozen)
        self.assertEqual(e.render(2.4)[105:109], frozen)

    def test_kick_step_reflects_at_limits_and_handles_batched_hits(self):
        e = self.step_engine()
        e.update({"kick_step": 0.25})
        e.cue.feed(cue(1000, 1, 10, 0), 1)
        e.render(1)
        e.cue.feed(cue(1100, 2, 13, 0), 1.1)  # three kicks, one snapshot
        e.render(1.1)
        self.assertAlmostEqual(e._step_targets[4][0], 0.575)
        self.assertEqual(e._step_directions[4], -1)
        for i in range(3, 203):
            t = 1+i/20
            e.cue.feed(cue(int(t*1000), i, i+10, 0), t)
            frame = e.render(t)
            self.assertTrue(0.35 <= int.from_bytes(frame[105:107], "big")/65535 <= 0.65)

    def test_preview_queue_coalesces_without_losing_control_order(self):
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]/"panel"))
        from link import Outbox
        queue = Outbox()
        queue.set("brightness", 0.3)
        for i in range(100):
            queue.latest_command("fixtures", f"dmxpreview {i}")
        queue.command("state")
        self.assertEqual(queue.take(), ["set brightness 0.3", "dmxpreview 99", "state"])
        self.assertEqual(queue.take(), [])

    def test_patch_bounds_overlap_and_roundtrip(self):
        cfg = default_config()
        validate(cfg)
        for key, value in (("address", 507), ("trim", float("nan"))):
            bad = copy.deepcopy(cfg)
            bad["fixtures"][0][key] = value
            with self.assertRaises(ValueError):
                validate(bad)
        cfg["fixtures"][1]["address"] = 7
        with self.assertRaises(ValueError):
            validate(cfg)
        with tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).parent) as directory:
            path = pathlib.Path(directory)/"patch.json"
            save(path, default_config())
            self.assertEqual(load(path), default_config())

    def test_cue_events_stale_duplicate_reboot_and_wrap(self):
        c = Cue()
        self.assertTrue(c.feed(cue(), 1))
        self.assertLess(c.hit_at, 0)
        self.assertTrue(c.feed(cue(1050, 2, 1, 0.02), 1.05))
        self.assertAlmostEqual(c.hit_at, 1.03)
        self.assertFalse(c.feed(cue(1050, 2, 1, 0.02), 1.2))
        self.assertFalse(c.feed(cue(1000, 1), 1.3))
        self.assertFalse(c.fresh(2))
        c.feed(cue(10, 1, 12, 0, session="new"), 2)
        self.assertLess(c.hit_at, 0)
        c.ms = 0xfffffff0
        self.assertTrue(c.feed(cue(20, 2, 13, 0, session="new"), 2.05))
        self.assertFalse(c.feed(cue().replace("0.5", "nan"), 3))

    def test_par_mapping_blackout_and_stale_follow(self):
        cfg = default_config()
        cfg["fixtures"][0].update(strobe_off=9, manual=17, speed_off=4)
        e = Engine(cfg)
        e.update(dict(follow=False, blackout=False, master=1, color=[1, 0.5, 0]))
        self.assertEqual(e.render(1)[:7], bytes([255, 255, 128, 0, 9, 17, 4]))
        self.assertEqual(e.render(2, dark=True)[0], 0)
        e.update(dict(follow=True))
        self.assertEqual(e.render(3)[0], 0)
        e.cue.feed(cue(), 3)
        self.assertEqual(e.render(3)[0], 255)
        self.assertEqual(e.render(4)[0], 0)
        e.config["fixtures"][0]["enabled"] = False
        frame = e.render(4)
        self.assertEqual(frame[0], 0)
        self.assertEqual(frame[4:7], bytes([9, 17, 4]))

    def test_scanner_encoding_and_command_exclusion(self):
        cfg = default_config()
        cfg["fixtures"][4].update(enabled=True, trim=1, pan_min=0.5, pan_max=0.5,
                                  tilt_min=0.25, tilt_max=0.25)
        e = Engine(cfg)
        e.update(dict(follow=False, blackout=False, master=1, scanners=1))
        frame = e.render(1)
        self.assertEqual(frame[100], 0)
        self.assertEqual(frame[101], 255)
        self.assertEqual(frame[105:109], bytes([128, 0, 64, 0]))
        self.assertEqual(e.render(2, dark=True)[101], 0)
        cfg["fixtures"][4]["control"] = 240
        with self.assertRaises(ValueError):
            validate(cfg)

    def test_motion_limits_and_blackout_hold(self):
        cfg = default_config()
        cfg["fixtures"][4]["enabled"] = True
        e = Engine(cfg)
        e.update(dict(follow=False, blackout=False, movement="Circle", size=1))
        for i in range(300):
            frame = e.render(i/30)
            self.assertTrue(0.35 <= int.from_bytes(frame[105:107], "big")/65535 <= 0.65)
        self.assertEqual(e.render(11, dark=True)[105:109], frame[105:109])

    def test_worker_heartbeat_disarms(self):
        r = Runtime(default_config())
        try:
            r.update(dict(follow=False, blackout=False))
            r.heartbeat = time.monotonic() - 2
            r._frame()
            self.assertFalse(r.snapshot()["enabled"])
            self.assertEqual(r.frame[0], 0)
        finally:
            r.close()
        self.assertFalse(r.thread.is_alive())

    def test_ola_shutdown_sends_dark_frame_and_full_universe(self):
        frames = []

        class Wrapper:
            def __init__(self):
                self.events = []
                self.running = True
                self.counter = 0

            def Client(self):
                return self

            def AddEvent(self, ms, callback):
                self.counter += 1
                heapq.heappush(self.events, (time.monotonic()+ms/1000, self.counter, callback))

            def SendDmx(self, universe, data, callback):
                frames.append(bytes(data))
                self.AddEvent(10, lambda: callback(types.SimpleNamespace(Succeeded=lambda: True)))

            def Run(self):
                while self.running:
                    when, _, action = heapq.heappop(self.events)
                    time.sleep(max(0, when-time.monotonic()))
                    action()

            def Stop(self):
                self.running = False

        modules = {"ola": types.ModuleType("ola"),
                   "ola.ClientWrapper": types.SimpleNamespace(ClientWrapper=Wrapper)}
        with mock_patch.dict(sys.modules, modules):
            cfg = default_config()
            cfg["fixtures"][4]["enabled"] = True
            r = Runtime(cfg, "ola")
            try:
                deadline = time.monotonic() + 1
                while r.status != "OLA connected" and time.monotonic() < deadline:
                    time.sleep(0.01)
                r.update(dict(follow=False, blackout=False))
                time.sleep(0.08)
            finally:
                r.close()
            self.assertTrue(any(frame[0] > 0 and frame[101] > 0 for frame in frames))
            self.assertTrue(all(len(frame) == 512 for frame in frames))
            self.assertEqual(frames[-1][0], 0)
            self.assertFalse(r.thread.is_alive())


if __name__ == "__main__":
    unittest.main()

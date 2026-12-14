"""Run: python -m unittest discover -s Control/dmx -p "test_*.py"

The party room lighting: profiles, patch, looks that never go dark, holds, Auto, MPK routing."""
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "Control"), str(ROOT / "Control" / "panel")]
from dmx import profiles
from dmx.config import (default_config, validate, new_fixture, next_free_address, migrate, save,
                        load)
from dmx.engine import Engine, LOOKS
from dmx.room import Room
from midi_in import Pad, Wheel, Disconnected


def cue(seq, hits, bass=0.8, age=0.0, session="s"):
    return f"# dmx 1 {session} {seq * 25} {seq} {hits} {age} {bass} 1 0 0 3 0 0.1"


def par(frame, n):
    """(dimmer, r, g, b) of PAR n (1-4) in the default patch."""
    start = (1, 8, 15, 22)[n - 1] - 1
    return tuple(frame[start:start + 4])


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class ProfileTests(unittest.TestCase):
    def test_shipped_profiles_load(self):
        loaded = profiles.load_all()
        self.assertEqual(profiles.errors(), {})
        for pid in ("par7", "roboscan518", "keobin16", "rgb3", "rgbw4", "drgbw5"):
            self.assertIn(pid, loaded)
        self.assertEqual(profiles.channels("par7"), 7)
        self.assertEqual(profiles.channels("roboscan518"), 9)
        self.assertEqual(profiles.channels("keobin16"), 16)

    def test_a_new_json_file_is_a_new_fixture_type(self):
        with tempfile.TemporaryDirectory() as folder:
            pathlib.Path(folder, "mover.json").write_text(json.dumps(
                {"name": "Tiny mover", "group": "beam", "channels": ["pan", "tilt", "dimmer", "red", "green", "blue"]}))
            pathlib.Path(folder, "broken.json").write_text('{"name": "x", "group": "wash", "channels": ["lasers"]}')
            loaded = profiles.load_all(folder)
            self.assertIn("mover", loaded)
            self.assertIn("broken", profiles.errors())      # a typo skips one file, nothing else
        profiles.load_all()


class PatchTests(unittest.TestCase):
    def test_default_patch(self):
        c = validate(default_config())
        self.assertEqual([f["address"] for f in c["fixtures"]], [1, 8, 15, 22, 101, 110])
        self.assertEqual([f["group"] for f in c["fixtures"]], ["wash"] * 4 + ["beam"] * 2)
        self.assertRegex(c["pin"], r"^\d{4}$")

    def test_overlap_named_and_next_free(self):
        c = default_config()
        c["fixtures"].append(new_fixture("rgb3", "Extra", 6))
        with self.assertRaisesRegex(ValueError, "Extra .* overlaps PAR 1 at address 6"):
            validate(c)
        c["fixtures"].pop()
        self.assertEqual(next_free_address(c, "rgbw4"), 29)

    def test_v2_patch_migrates(self):
        old = {"version": 2, "universe": 1, "hz": 30, "fixtures": [
            {"name": "PAR 1", "kind": "par", "address": 40, "enabled": True, "trim": 1.0, "sample_x": 1.0,
             "sample_y": 2.0, "sample_row": True, "strobe_off": 0, "manual": 0, "speed_off": 0},
            {"name": "Scan", "kind": "scanner", "address": 200, "enabled": False, "pan_min": 0.2, "pan_max": 0.8,
             "tilt_min": 0.3, "tilt_max": 0.6, "pan_invert": True, "tilt_invert": False}],
            "scenes": {"x": {}}}
        c = validate(old)
        self.assertEqual(c["version"], 3)
        self.assertEqual(c["fixtures"][0], {"name": "PAR 1", "profile": "par7", "address": 40,
                                            "group": "wash", "enabled": True})
        self.assertEqual(c["fixtures"][1]["pan_range"], [0.2, 0.8])
        self.assertTrue(c["fixtures"][1]["pan_invert"])
        self.assertNotIn("scenes", c)

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "dmx.json"
            self.assertEqual(len(load(path)["fixtures"]), 6)          # missing file = default
            saved = save(path, default_config())
            self.assertEqual(load(path), saved)


class LookTests(unittest.TestCase):
    def setUp(self):
        self.e = Engine(default_config())
        self.e.brightness = 1.0

    def run_for(self, start, seconds, kicks_every=None, bass=0.8, levels=None):
        t, seq, hits, frame = start, 0, 0, None
        next_kick = start
        while t < start + seconds:
            seq += 1
            if kicks_every and t >= next_kick:
                hits += 1
                next_kick += kicks_every
            self.e.cue.feed(cue(seq, hits, bass), t)
            frame = self.e.render(t)
            if levels is not None and t >= start + seconds - 1:
                levels.append(par(frame, 1)[0])
            t += 1 / 30
        return frame, t

    def test_never_dark_without_music(self):
        for look in LOOKS:
            self.e.set_look(look, 0)
            frame = self.e.render(10)
            dim, r, g, b = par(frame, 1)
            self.assertGreater(dim, 40, look)             # the floor holds with no cues at all
            self.assertEqual(max(r, g, b), 255, look)     # colour at full, level on the dimmer

    def test_mod_wheel_bottom_still_glows_and_blackout_is_dark(self):
        self.e.brightness = 0.0
        self.assertGreater(par(self.e.render(1), 1)[0], 0)
        self.e.blackout = True
        frame = self.e.render(2)
        self.assertEqual(max(frame[:28]), 0)               # PARs: dimmer and colour all off
        self.assertEqual((frame[101], frame[110]), (0, 0))  # scanner dimmers off; they hold position

    def test_kicks_pump_hype_and_not_chill(self):
        self.e.set_look("hype", 0)
        levels = []
        frame, t = self.run_for(0, 2, kicks_every=0.5, levels=levels)
        self.assertGreater(max(levels) - min(levels), 80)  # visible pump on each kick
        self.e.set_look("chill", t)
        chill = []
        frame, t = self.run_for(t + 1, 2, kicks_every=0.5, levels=chill)
        self.assertLess(max(chill) - min(chill), 3)

    def test_strobe_follows_the_ceiling_rate_from_the_press(self):
        self.e.strobe, self.e.strobe_bpm = True, 120       # a flash every 0.5 s, lit 75 ms
        lit = [par(self.e.render(5 + k / 100), 1)[0] == 255 for k in range(100)]
        self.assertTrue(lit[0])                            # flashes on the press itself
        self.assertFalse(lit[20])
        self.assertTrue(lit[50])                           # next beat
        self.assertEqual(sum(1 for a, b in zip([False] + lit, lit) if b and not a), 2)

    def test_strobe_flashes_white(self):
        self.e.strobe = True
        frames = [par(self.e.render(1 + k / 60), 1) for k in range(12)]
        self.assertIn((255, 255, 255, 255), frames)
        self.assertIn(0, [f[0] for f in frames])

    def test_chase_gives_each_par_its_own_colour(self):
        self.e.chase = True
        frame = self.e.render(1)
        colours = {par(frame, n)[1:] for n in range(1, 5)}
        self.assertEqual(len(colours), 4)

    def test_scanners_move_and_lasers_only_in_party_looks(self):
        c = default_config()
        c["fixtures"].append(new_fixture("keobin16", "Laser", 201))
        e = Engine(c)
        e.set_look("groove", 0)
        pans = {e.render(t / 10)[105] for t in range(0, 100, 7)}
        self.assertGreater(len(pans), 3)
        self.assertEqual(e.render(11)[200], 0)            # laser off in Groove
        e.set_look("party", 11)
        self.assertGreaterEqual(e.render(12)[200], 10)     # on (10-255 range) in Party

    def test_identify_flashes_one_fixture(self):
        self.e.blackout = False
        self.e.identify[2] = 5.0
        frames = [self.e.render(1 + k / 8) for k in range(8)]
        self.assertIn((255, 255, 255, 255), [par(f, 3) for f in frames])

    def test_auto_follows_energy(self):
        self.e.set_auto(True, 0)
        self.run_for(0, 20)                                # no kicks: settles on Chill
        self.assertEqual(self.e.current_look(), "chill")
        self.run_for(20, 25, kicks_every=0.45, bass=0.9)   # fast, heavy kicks: Hype
        self.assertEqual(self.e.current_look(), "hype")
        self.e.set_look("groove", 50)                      # a look pad turns Auto off
        self.assertFalse(self.e.auto)


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.room = Room(pathlib.Path(self.folder.name) / "dmx.json", "preview", clock=self.clock)

    def tearDown(self):
        self.room.close()
        self.folder.cleanup()

    def test_bank_b_pads_and_wheels(self):
        r = self.room
        r.apply(Pad("B", 3, True)); r.apply(Pad("B", 3, False))
        self.assertEqual(r.snapshot()["look"], "hype")
        r.apply(Pad("B", 5, True))
        self.assertTrue(r.snapshot()["strobe"])
        r.apply(Pad("B", 5, False))
        self.assertFalse(r.snapshot()["strobe"])
        r.apply(Pad("B", 6, True))
        self.assertTrue(r.snapshot()["blackout"])
        r.apply(Disconnected())                           # an unplugged MPK can't leave it dark
        self.assertFalse(r.snapshot()["blackout"])
        r.apply(Pad("B", 4, True))
        self.assertTrue(r.snapshot()["chase"])
        r.apply(Pad("B", 7, True))
        self.assertTrue(r.snapshot()["auto"])
        r.apply(Wheel("modulation", 0.25))
        self.assertAlmostEqual(r.snapshot()["brightness"], 0.25)
        r.apply(Wheel("pitch", 0.03))
        self.assertEqual(r.engine.hit, 0.0)               # dead zone
        self.assertEqual([s[0] for s in r.pad_states()],
                         ["Chill", "Groove", "Party", "Hype", "Rainbow", "Strobe", "Blackout", "Auto"])

    def test_patch_edit_saves_and_refuses_overlaps(self):
        r = self.room
        fixtures = r.patch()["fixtures"]
        fixtures.append(new_fixture("rgbw4", "Bar", next_free_address(r.patch(), "rgbw4")))
        r.save_patch(fixtures)
        self.assertEqual(load(r.path)["fixtures"][-1]["name"], "Bar")
        bad = r.patch()["fixtures"]
        bad[-1]["address"] = 1
        with self.assertRaisesRegex(ValueError, "overlaps"):
            r.save_patch(bad)
        self.assertEqual(r.patch()["fixtures"][-1]["address"], 29)   # unchanged after a refusal


class WheelFloodTests(unittest.TestCase):
    def test_mod_wheel_does_not_wake_the_screen_per_step(self):
        with tempfile.TemporaryDirectory() as folder:
            room = Room(pathlib.Path(folder) / "dmx.json", "preview")
            calls = []
            room.listen(lambda: calls.append(1))
            for i in range(128):
                room.apply(Wheel("modulation", i / 127))
            self.assertEqual(calls, [])                   # the panel polls brightness at 10 Hz
            self.assertAlmostEqual(room.snapshot()["brightness"], 1.0)
            room.close()


class StrobeSyncTests(unittest.TestCase):
    def setUp(self):
        from midi_router import StrobeSync
        from model import Model
        self.folder = tempfile.TemporaryDirectory()
        self.model = Model(preset_dir=self.folder.name)
        self.room = Room(pathlib.Path(self.folder.name) / "dmx.json", "preview")
        from midi_router import BlackoutSync
        self.sync = StrobeSync(self.model, self.room)
        BlackoutSync(self.model, self.room)
        self.sent = []
        self.model.link = type("L", (), {"set": lambda _, k, v: self.sent.append((k, v))})()

    def tearDown(self):
        self.room.close()
        self.folder.cleanup()

    def on(self):
        return self.model.strobing, self.room.engine.strobe

    def test_ceiling_pad_strobes_the_room_at_k1_rate(self):
        self.model.apply(Pad("A", 4, True, 100))
        self.assertEqual(self.on(), (True, True))
        self.assertEqual(self.room.engine.strobe_bpm, self.model.strobe_bpm())
        self.model.apply(Pad("A", 4, False, 0))
        self.assertEqual(self.on(), (False, False))

    def test_room_pad_and_phone_strobe_the_ceiling_until_the_last_lets_go(self):
        self.room.apply(Pad("B", 5, True, 100))
        self.assertEqual(self.on(), (True, True))
        self.model.apply(Pad("A", 4, True, 100))
        self.room.apply(Pad("B", 5, False, 0))
        self.assertEqual(self.on(), (True, True))          # A5 still held
        self.room.hold("strobe", True, source="phone")
        self.model.apply(Pad("A", 4, False, 0))
        self.assertEqual(self.on(), (True, True))          # phone still holding
        self.room.hold("strobe", False, source="phone")
        self.assertEqual(self.on(), (False, False))

    def test_blackout_darkens_ceiling_and_room_then_restores_brightness(self):
        level = self.model.setting("brightness", "global").value
        self.room.apply(Pad("B", 6, True, 100))
        self.assertTrue(self.room.engine.blackout and self.model.blacked_out)
        self.assertEqual(self.sent[-1], ("brightness", 0))
        self.room.hold("blackout", True, source="phone")
        self.room.apply(Pad("B", 6, False, 0))
        self.assertTrue(self.room.engine.blackout)          # phone still holding
        self.room.hold("blackout", False, source="phone")
        self.assertFalse(self.room.engine.blackout or self.model.blacked_out)
        self.assertEqual(self.sent[-1], ("brightness", level))
        self.assertEqual(self.model.setting("brightness", "global").value, level)

    def test_a6_blacks_out_everything_on_any_page(self):
        self.model.apply(Pad("A", 5, True, 100))
        self.assertTrue(self.room.engine.blackout and self.model.blacked_out)
        self.assertEqual(self.sent[-1], ("brightness", 0))
        self.model.apply(Pad("A", 5, False, 0))
        self.assertFalse(self.room.engine.blackout or self.model.blacked_out)
        self.assertNotIn(5, [i for i, e in enumerate(self.model.effect_pads()) if e is not None])

    def test_unplugging_the_mpk_stops_pad_strobes(self):
        self.room.apply(Pad("B", 5, True, 100))
        self.room.apply(Disconnected())
        self.model.apply(Disconnected())
        self.assertEqual(self.on(), (False, False))


class RouterTests(unittest.TestCase):
    def setUp(self):
        from midi_router import PartyRouter
        self.clock = Clock()
        self.ceiling, self.room = [], []
        self.router = PartyRouter(self.ceiling.append, self.room.append, clock=self.clock)

    def test_bank_b_goes_to_room_and_a8_tap_still_pages(self):
        r = self.router
        r.send(Pad("B", 0, True)); r.send(Pad("B", 0, False))
        r.send(Wheel("modulation", 0.5))
        self.assertEqual(len(self.room), 3)
        r.send(Pad("A", 7, True))
        self.assertEqual(self.ceiling, [])                 # held back until we know it's a tap
        self.clock.t += 0.2
        r.send(Pad("A", 7, False))
        self.assertEqual(self.ceiling, [Pad("A", 7, True), Pad("A", 7, False)])

    def test_hold_a8_for_ceiling_extras(self):
        r = self.router
        r.send(Pad("A", 7, True))
        self.clock.t += 1.1
        r.tick()
        self.assertTrue(r.extras)
        r.send(Pad("B", 4, True))
        r.send(Pad("A", 7, False))                         # let go of A8 before the B pad
        self.assertFalse(r.extras)
        r.send(Pad("B", 4, False))
        self.assertEqual(self.ceiling, [Pad("B", 4, True), Pad("B", 4, False)])
        self.assertEqual(self.room, [])                    # no A8 page, no stray room press


if __name__ == "__main__":
    unittest.main()

"""Run: python -m unittest discover -s Control/dmx -p "test_*.py"

The addressable patch: profiles, any address, clear clashes, old patches, many following fixtures."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from dmx import profiles
from dmx.config import (default_config, validate, new_fixture, next_free_address, clashes,
                        sample_plan, STRIP_X, KICK_RUSH_END_Y)
from dmx.engine import Engine


def point_sampled(config):
    """The default patch with each PAR on its own corner point rather than the end row."""
    from dmx.config import ROOM_CORNERS
    pars = [f for f in config["fixtures"] if "sample_row" in f]
    for f, (x, y) in zip(pars, ROOM_CORNERS):
        f.update(sample_row=False, sample_x=x, sample_y=y)
    return config


def cue_v2(samples, session="abc", ms=1000, seq=1):
    flat = " ".join(f"{v:g}" for rgb in samples for v in rgb)
    return f"# dmx 2 {session} {ms} {seq} 0 999 0.5 1 0 0 0 10 1 {flat}"


class PatchTests(unittest.TestCase):
    def test_any_address_any_order(self):
        c = default_config()
        c["fixtures"][0]["address"] = 400          # a PAR above the scanners
        c["fixtures"][4]["address"] = 2            # a scanner at the bottom
        c["fixtures"][1]["address"] = 300
        validate(c)
        e = Engine(c)
        e.update(dict(follow=False, blackout=False, master=1, color=[1, 0, 0]))
        frame = e.render(1)
        self.assertEqual(frame[399:403], bytes([255, 255, 0, 0]))  # PAR 1 at 400
        self.assertGreater(frame[2], 0)                            # scanner dimmer at 2+1

    def test_overlap_names_both_fixtures(self):
        c = default_config()
        c["fixtures"][1]["address"] = 5
        with self.assertRaises(ValueError) as err:
            validate(c)
        self.assertIn("PAR 2", str(err.exception))
        self.assertIn("PAR 1", str(err.exception))
        self.assertEqual(clashes(c), [("PAR 1", "PAR 2")])

    def test_next_free_address(self):
        c = default_config()
        self.assertEqual(next_free_address(c, "par"), 29)
        self.assertEqual(next_free_address(c, "laser", start=100), 119)
        self.assertEqual(next_free_address(c, "rgb3", start=27), 29)

    def test_old_patch_migrates_and_unverified_fixtures_output(self):
        c = default_config()
        c["version"] = 1
        for f in c["fixtures"]:
            f["verified"] = False
        v = validate(c)
        self.assertEqual(v["version"], 2)
        self.assertTrue(all("verified" not in f for f in v["fixtures"]))

    def test_generic_color_profiles(self):
        c = default_config()
        c["fixtures"].append(new_fixture("rgbw4", "Wash", 200))
        c["fixtures"].append(new_fixture("drgb4", "Bar", 210))
        c["fixtures"].append(new_fixture("rgb3", "Strip", 220))
        e = Engine(validate(c))
        e.update(dict(follow=False, blackout=False, master=0.5, color=[1, 1, 0.5]))
        frame = e.render(1)
        # RGBW: white = common part (0.5), folded level 0.5.
        self.assertEqual(list(frame[199:203]), [64, 64, 0, 64])
        # Dimmer + RGB: level on the dimmer, full-scale colour.
        self.assertEqual(list(frame[209:213]), [128, 255, 255, 128])
        self.assertEqual(list(frame[219:222]), [128, 128, 64])
        for kind in profiles.KINDS:
            self.assertGreater(profiles.channels(kind), 0)

    def test_follow_samples_for_more_than_four_fixtures(self):
        c = point_sampled(default_config())
        for i in range(2):
            c["fixtures"].append(new_fixture("rgb3", f"Extra {i}", 300 + 3 * i, sample_x=100.0 + 50 * i))
        e = Engine(validate(c))
        e.update(dict(follow=True, blackout=False, master=1))
        samples = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (0, 1, 1), (1, 0, 1)]
        self.assertTrue(e.cue.feed(cue_v2(samples), 1))
        frame = e.render(1)
        self.assertEqual(list(frame[299:302]), [0, 255, 255])
        self.assertEqual(list(frame[302:305]), [255, 0, 255])
        self.assertFalse(e.cue.feed(cue_v2([(1, 0, 0)] * 13, seq=2), 1.1))  # at most 12

    def test_chase_runs_over_every_color_fixture(self):
        c = default_config()
        c["fixtures"].append(new_fixture("rgb3", "Fifth", 300))
        e = Engine(validate(c))
        e.update(dict(follow=False, blackout=False, master=1, chase=True, color=[1, 1, 1]))
        lit = []
        for hits in range(5):
            e.cue.hits = hits
            frame = e.render(1 + hits)
            dims = [frame[0], frame[7], frame[14], frame[21], frame[299]]
            lit.append(max(range(5), key=lambda i: dims[i]))
        self.assertEqual(lit, [0, 1, 2, 3, 4])

    def test_default_pars_sample_the_kick_rush_end_row(self):
        points, groups = sample_plan(default_config())
        self.assertEqual(points, [(x, KICK_RUSH_END_Y) for x in STRIP_X])
        self.assertEqual(groups, [list(range(10))] * 4)

    def test_row_fixture_averages_its_row(self):
        e = Engine(validate(default_config()))
        e.update(dict(follow=True, blackout=False, master=1, pars=1, pulse=0, chase=False))
        samples = [(1, 0, 0)] * 5 + [(0, 0, 1)] * 5          # half the row red, half blue
        e.cue.feed(cue_v2(samples), 1.0)
        for t in (1.0, 1.5, 2.0):                         # let the 80 ms colour smoothing settle
            frame = e.render(t)
        # PAR 1: dimmer, then R G B at full scale, so half red and half blue
        self.assertEqual(list(frame[1:4]), [128, 0, 128])
        self.assertEqual(list(frame[8:11]), [128, 0, 128])  # PAR 2 sees the same row

    def test_mixed_points_and_rows_fit_twelve_samples(self):
        c = default_config()
        c["fixtures"][0]["sample_row"] = False
        c["fixtures"][0]["sample_x"], c["fixtures"][0]["sample_y"] = 50.0, 280.0
        c["fixtures"][1]["sample_y"] = 200.0                 # a second row: 1 + 10 + 10 > 12
        points, groups = sample_plan(validate(c))
        self.assertLessEqual(len(points), 12)
        self.assertEqual(len(groups[0]), 1)
        self.assertEqual(len(groups[1]), 5)                  # rows thinned to every other strip
        self.assertEqual(groups[2], groups[3])               # PARs 3 and 4 share the end row

    def test_old_patch_without_sample_row_is_point_sampled(self):
        c = default_config()
        for f in c["fixtures"]:
            f.pop("sample_row", None)
        points, groups = sample_plan(validate(c))
        self.assertEqual([len(g) for g in groups], [1, 1, 1, 1])


if __name__ == "__main__":
    unittest.main()

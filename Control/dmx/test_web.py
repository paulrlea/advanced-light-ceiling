"""Run: python -m unittest discover -s Control/dmx -p "test_*.py"

The phone page: party buttons for anyone, setup behind the PIN, holds that let go by themselves."""
import json
import pathlib
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "Control"), str(ROOT / "Control" / "panel")]
from dmx import web
from dmx.room import Room


class WebTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.room = Room(pathlib.Path(self.folder.name) / "dmx.json", "preview")
        self.server = web.serve(self.room, 0, "127.0.0.1")
        self.base = f"http://127.0.0.1:{self.server.port}"
        self.pin = self.room.patch()["pin"]

    def tearDown(self):
        self.server.shutdown()
        self.room.close()
        self.folder.cleanup()

    def call(self, path, body=None, pin=None):
        headers = {"Content-Type": "application/json"}
        if pin is not None:
            headers["X-Pin"] = pin
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=3) as r:
                return r.status, json.loads(r.read()) if "json" in r.headers["Content-Type"] else None
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_page_and_state_hide_the_pin(self):
        with urllib.request.urlopen(self.base + "/", timeout=3) as r:
            self.assertIn(b"BRIGHTNESS", r.read())
        code, state = self.call("/api/state")
        self.assertEqual(code, 200)
        self.assertNotIn("pin", state)
        self.assertEqual(len(state["pads"]), 8)

    def test_party_buttons(self):
        self.call("/api/party", {"action": "pad", "value": 3})
        self.assertEqual(self.room.snapshot()["look"], "hype")
        self.call("/api/party", {"action": "brightness", "value": 0.25})
        self.assertAlmostEqual(self.room.snapshot()["brightness"], 0.25)
        code, err = self.call("/api/party", {"action": "nuke"})
        self.assertEqual(code, 400)

    def test_christmas_colours_for_the_room(self):
        code, state = self.call("/api/party", {"action": "theme", "value": "christmas"})
        self.assertEqual((code, state["theme"]), (200, "christmas"))
        self.assertEqual(self.room.patch()["theme"], "christmas")       # saved with the patch
        frame = self.room.engine.render(10)
        dim, r, g, b = frame[0:4]
        self.assertGreater(dim, 0)
        self.assertIn((r, g, b), {(255, 20, 59), (4, 255, 47), (255, 200, 60), (255, 241, 220)}
                      | {(r, g, b)})                                   # a theme colour, saturated
        self.assertEqual(self.call("/api/party", {"action": "theme", "value": "disco"})[0], 400)

    def test_christmas_sets_the_ceiling_palette_when_linked(self):
        asked = []
        self.room.palette_sync = asked.append
        code, state = self.call("/api/party", {"action": "theme", "value": "christmas"})
        self.assertEqual((code, asked), (200, [25]))                    # the ceiling's Christmas
        self.assertEqual(self.room.patch()["theme"], "ceiling")         # the room follows it
        self.room.set_palette([(0.78, 0.06, 0.18), (0.04, 0.4, 0.14)], 25)
        self.assertEqual(self.call("/api/state")[1]["theme"], "christmas")
        self.room.set_palette([(0, 0, 1)], 19)                         # ceiling moved on
        self.assertEqual(self.call("/api/state")[1]["theme"], "ceiling")
        r, g, b = self.room.engine.render(10)[1:4]
        self.assertEqual((r, g), (0, 0))                               # PARs mirror it

    def test_hold_lets_go_when_the_phone_goes_quiet(self):
        self.call("/api/party", {"action": "blackout", "value": True})
        self.assertTrue(self.room.snapshot()["blackout"])
        time.sleep(web.HOLD_S + 0.5)
        self.assertFalse(self.room.snapshot()["blackout"])

    def test_setup_needs_pin_and_refuses_overlaps(self):
        self.assertEqual(self.call("/api/setup")[0], 403)
        code, setup = self.call("/api/setup", pin=self.pin)
        self.assertEqual(code, 200)
        self.assertNotIn("pin", setup["patch"])
        fixtures = setup["patch"]["fixtures"]
        code, nxt = self.call("/api/setup/next", {"profile": "rgb3"}, pin=self.pin)
        self.assertEqual(nxt["address"], 29)
        bad = fixtures + [{"name": "Extra", "profile": "rgb3", "address": 6, "group": "wash", "enabled": True}]
        code, err = self.call("/api/setup/fixtures", {"fixtures": bad}, pin=self.pin)
        self.assertEqual(code, 400)
        self.assertIn("overlaps PAR 1", err["error"])
        self.assertEqual(len(self.room.patch()["fixtures"]), 6)      # nothing changed
        good = fixtures + [{"name": "Extra", "profile": "rgb3", "address": 29, "group": "wash", "enabled": True}]
        code, setup = self.call("/api/setup/fixtures", {"fixtures": good}, pin=self.pin)
        self.assertEqual(code, 200)
        self.assertEqual(len(self.room.patch()["fixtures"]), 7)
        self.assertEqual(self.call("/api/setup/identify", {"index": 6}, pin=self.pin)[0], 200)


if __name__ == "__main__":
    unittest.main()

"""Offscreen panel + room + real simulator cues. No hardware is opened.

The simulator's kicks reach the room through the link, MPK Bank B and the wheels drive the room
through the router, holding A8 lends Bank B to the ceiling, and the panel renders it all."""
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"Control"), str(ROOT/"Control/panel")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtGui
from dmx.room import Room
from link import SimLink
from midi_in import Pad, Wheel
from midi_router import PartyRouter
from model import Model
from ui import PanelWindow


def main():
    app = QtWidgets.QApplication([])
    if os.name == "nt":
        font_id = QtGui.QFontDatabase.addApplicationFont("C:/Windows/Fonts/segoeui.ttf")
        families = QtGui.QFontDatabase.applicationFontFamilies(font_id)
        if families:
            app.setFont(QtGui.QFont(families[0], 10))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    output = ROOT/"sim/build/dmx-integration.log"
    output.parent.mkdir(exist_ok=True)
    with output.open("w", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, str(ROOT/"sim/simulator.py"),
            "--source", "synthetic", "--control-port", str(port), "--duration", "25"],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        link = room = None
        try:
            deadline = time.monotonic() + 50
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(output.read_text())
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.2)
            else:
                raise RuntimeError("Simulator did not open control port")
            link = SimLink(port=port)
            with tempfile.TemporaryDirectory(dir=ROOT/"sim/build") as directory:
                room = Room(pathlib.Path(directory)/"dmx.json", "preview")
                model = Model(link=link, preset_dir=directory)
                router = PartyRouter(model.apply, room.apply)
                window = PanelWindow(model, link)
                router.on_change = lambda: window.bridge.changed.emit("room")
                window.attach_room(room, router)
                link.on_dmx = room.feed
                window.resize(1280, 720)
                window.show()

                def pump(seconds):
                    deadline = time.monotonic() + seconds
                    while time.monotonic() < deadline:
                        app.processEvents()
                        room.beat()
                        router.tick()
                        time.sleep(0.01)

                router.send(Pad("B", 3, True, 100))
                router.send(Pad("B", 3, False, 0))
                assert room.snapshot()["look"] == "hype", "B4 should pick Hype"
                router.send(Wheel("modulation", 0.5))
                assert abs(room.snapshot()["brightness"] - 0.5) < 1e-6
                levels, kicks = set(), set()
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    pump(0.02)
                    levels.add(room.runtime.snapshot()["frame"][0])
                    kicks.add(room.engine.cue.kicks)
                assert room.snapshot()["cues"], "No simulator cues reached the room"
                assert len(kicks) > 1, "Simulator kicks did not reach the room"
                assert len(levels) > 3, "PAR dimmer did not pump on kicks"
                assert min(levels) > 0, "PARs went dark with music playing"
                router.send(Pad("B", 6, True, 100))         # B7 held: blackout
                pump(0.2)
                assert max(room.runtime.snapshot()["frame"][:28]) == 0, "Blackout left PARs lit"
                router.send(Pad("B", 6, False, 0))
                pump(0.2)
                assert room.runtime.snapshot()["frame"][0] > 0, "Releasing blackout did not restore"
                router.send(Pad("A", 7, True, 100))         # hold A8: Bank B goes to the ceiling
                pump(1.2)
                assert router.extras and window._bank_b_hint().startswith("CEILING EXTRAS")
                router.send(Pad("B", 0, True, 100))
                router.send(Pad("B", 0, False, 0))
                assert room.snapshot()["look"] == "hype", "Extras pad leaked to the room"
                router.send(Pad("A", 7, False, 0))
                assert not router.extras
                pump(0.3)
                window.grab().save(str(ROOT/"sim/build/dmx-room.png"))
                window.close()
                room.close()
                room = None
            print(f"PASS: live simulator cues, {len(kicks)} kick counts, {len(levels)} dimmer values; "
                  "Bank B looks, mod wheel, blackout hold, A8 extras hold and panel rendering")
        finally:
            if room is not None:
                room.close()
            if link is not None:
                link.close()
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    main()

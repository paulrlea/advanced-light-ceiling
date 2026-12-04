"""Offscreen UI + real simulator cue integration. No hardware is opened."""
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"Control"), str(ROOT/"Control/panel")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtGui
from dmx.ui import RoomDialog
from dmx.config import default_config, save
from link import SimLink
from model import Model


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
                config_path = pathlib.Path(directory)/"dmx.json"
                config = default_config()
                for f in config["fixtures"]:
                    f["enabled"] = True
                save(config_path, config)
                room = RoomDialog(Model(link=link, preset_dir=directory), link,
                                  config_path, "preview")
                room.show()
                room.runtime.update(dict(pulse=0.7))
                room.controls["movement"].setCurrentText("Kick step")
                room.controls["size"].setValue(60)
                room.controls["kick_step"].setValue(7)
                assert room.runtime.snapshot()["settings"]["kick_step"] == 0.07
                from midi_in import Knob
                room.midi_toggle.setChecked(True)
                before = room.runtime.snapshot()["settings"]["master"]
                room.apply_midi(Knob(0, 1))
                assert room.runtime.snapshot()["settings"]["master"] > before
                room.apply_midi(Knob(5, 1))
                assert abs(room.runtime.snapshot()["settings"]["kick_step"] - 0.08) < 1e-6
                room.midi_toggle.setChecked(False)
                frames, hits, positions = set(), set(), set()
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    app.processEvents()
                    state = room.runtime.snapshot()
                    frames.add(state["frame"][0])
                    positions.add(state["frame"][105:109])
                    hits.add(room.runtime.engine.cue.hits)
                    time.sleep(0.01)
                assert room.runtime.snapshot()["fresh"], "No simulator cues received"
                assert len(hits) > 1, "Bass-hit counter did not advance"
                assert len(frames) > 2, "PAR dimmer did not react"
                assert len(positions) > 2, "Scanners did not step on simulator kicks"
                assert "ok dmxpreview" in link.replies, "Simulator did not accept panel preview frames"
                room.runtime.update({"master": 0.37})
                with patch.object(QtWidgets.QInputDialog, "getText", return_value=("Test scene", True)):
                    room.save_scene()
                room.runtime.update({"master": 0.9})
                room.recall_scene()
                assert room.runtime.snapshot()["settings"]["master"] == 0.37
                room.blackout()
                for _ in range(20):
                    app.processEvents()
                    time.sleep(0.01)
                assert room.runtime.snapshot()["frame"][0] == 0
                # Worker, Qt snapshot and socket each have their own clock. Wait for
                # observable delivery rather than assuming a fixed 200 ms on a loaded PC.
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    app.processEvents()
                    with socket.create_connection(("127.0.0.1", port), timeout=2) as sock:
                        sock.sendall(b"dmxpreview\n")
                        reply = sock.makefile("r").readline().split()
                    if reply[:4] == ["#", "dmxpreview", "1", "panel"] and bytes.fromhex(reply[4])[0] == 0:
                        break
                    time.sleep(0.02)
                else:
                    raise AssertionError("Simulator map did not receive blackout")
                room.restore()
                room.fields["strobe_off"].setValue(7)
                room.apply_setup()
                assert room.runtime.engine.config["fixtures"][0]["strobe_off"] == 7
                assert room.runtime.snapshot()["enabled"]
                assert not room.runtime.snapshot()["settings"]["blackout"]
                room.tick()
                room.grab().save(str(ROOT/"sim/build/dmx-room.png"))
                room.shutdown()
                room.close()
            print(f"PASS: live simulator cues, {len(hits)} hit counts, {len(frames)} dimmer values; "
                  "panel-to-map preview/blackout, setup persistence, automatic restart and Qt rendering")
        finally:
            if room is not None:
                room.shutdown()
            if link is not None:
                link.close()
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    main()

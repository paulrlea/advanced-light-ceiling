"""LightCeiling control panel.

    python Control/panel/main.py                          # dry run, no hardware
    python Control/panel/main.py --link teensy            # send to the Teensy over USB serial
    python Control/panel/main.py --fullscreen             # on the Potato (QT_QPA_PLATFORM=linuxfb)
    python Control/panel/main.py --duration 5 --screenshot shot.png   # automated check

Keyboard stand-ins when the MPK isn't attached: 1-8 turn that knob up (Shift: down),
left/right arrows change effect, F1-F3 switch knob pages, Esc quits.
"""

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from PySide6 import QtCore, QtWidgets  # noqa: E402

import link as link_mod  # noqa: E402
import midi_in  # noqa: E402
from model import Model  # noqa: E402
from ui import PanelWindow  # noqa: E402


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--link", choices=["none", "teensy", "sim"], default="none",
                    help="where settings go (default: none, a dry run)")
    ap.add_argument("--port", help="serial port for --link teensy (default: auto-detect), "
                                   "or TCP port for --link sim (default: 5051)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="machine running the simulator, for --link sim")
    ap.add_argument("--no-midi", action="store_true", help="don't open the controller")
    ap.add_argument("--size", default="1280x720", help="window size, e.g. 1280x720")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--duration", type=float, help="close after N seconds (automated checks)")
    ap.add_argument("--stress", type=float, metavar="HZ",
                    help="feed synthetic knob events at HZ from a background thread, as a "
                         "stand-in for a joystick flood (performance checks)")
    ap.add_argument("--screenshot", help="save a PNG of the window before closing")
    return ap.parse_args()


def main():
    args = parse_args()
    try:
        link = link_mod.open_link(args.link, args.port, args.host)
    except OSError as e:
        print(f"link: {e}", file=sys.stderr)
        link = link_mod.NullLink()
        link.status = f"no link ({e})"

    model = Model(link=link)

    app = QtWidgets.QApplication(sys.argv)
    midi = None
    if not args.no_midi:
        midi = midi_in.MidiInput(model.apply)
        if not midi.start():
            print(f"controller: {midi.error}", file=sys.stderr)

    def midi_status():
        if midi is None or midi.port is None:
            return False, f"no controller ({midi.error if midi else 'disabled'})"
        return True, midi.port_name

    window = PanelWindow(model, link, midi_status)
    width, _, height = args.size.partition("x")
    window.resize(int(width), int(height))
    window.showFullScreen() if args.fullscreen else window.show()

    stress = None
    if args.stress:
        import threading
        import time

        def flood():
            step = 1
            while not stress.is_set():
                model.apply(midi_in.Knob(0, step))
                step = -step
                time.sleep(1.0 / args.stress)

        stress = threading.Event()
        threading.Thread(target=flood, daemon=True, name="stress").start()

    if args.screenshot:
        def shoot():
            path = pathlib.Path(args.screenshot)
            window.grab().save(str(path))
            print(f"screenshot: {path}")
        QtCore.QTimer.singleShot(int((args.duration or 1) * 1000) - 200, shoot)
    if args.duration:
        QtCore.QTimer.singleShot(int(args.duration * 1000), app.quit)

    code = app.exec()
    if stress is not None:
        stress.set()
    if midi is not None:
        midi.close()
    link.close()
    return code


if __name__ == "__main__":
    sys.exit(main())

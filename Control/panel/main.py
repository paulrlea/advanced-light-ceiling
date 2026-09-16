"""LightCeiling control panel.

    python Control/panel/main.py                          # dry run, no hardware
    python Control/panel/main.py --link teensy            # send to the Teensy over USB serial
    python Control/panel/main.py --fullscreen             # on the Potato (QT_QPA_PLATFORM=linuxfb)
    python Control/panel/main.py --duration 5 --screenshot shot.png   # automated check

Keyboard fallback when the MPK isn't attached (every control has a key):
  left/right  pick a knob        up/down   adjust it (Shift: ten steps)
  1-8         bank A pads        qwertyui  bank B pads (hold to strobe / save, as on the pads)
  z x         previous/next      c v       brightness boost/dim while held
  Esc         quit
"""

import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from PySide6 import QtCore, QtWidgets  # noqa: E402

import link as link_mod  # noqa: E402
import midi_in  # noqa: E402
from model import Model  # noqa: E402
from ui import PanelWindow  # noqa: E402


def _touch(path):
    """Proof of life for the watchdog: a Qt timer only fires while the event loop is running."""
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"{time.time():.0f}\n")
    except OSError:
        pass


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
    ap.add_argument("--log", metavar="FILE",
                    help="append timestamped lifecycle lines (start, links, controller, crashes)")
    ap.add_argument("--heartbeat", metavar="FILE",
                    help="touch this file every second; a stale one means the panel is stuck "
                         "(Control/deploy/panel-watchdog.sh restarts it)")
    ap.add_argument("--stress", type=float, metavar="HZ",
                    help="feed synthetic knob events at HZ from a background thread, as a "
                         "stand-in for a joystick flood (performance checks)")
    ap.add_argument("--screenshot", help="save a PNG of the window before closing")
    return ap.parse_args()


def make_logger(path):
    """One line per lifecycle event. Without this a dead panel leaves nothing to look at: the
    framebuffer keeps showing its last frame, so it looks frozen rather than gone."""
    import datetime

    def log(text):
        line = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {text}"
        print(line, flush=True)
        if path:
            try:
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except OSError:
                pass
    return log


def main():
    args = parse_args()
    log = make_logger(args.log)
    log(f"panel starting: link={args.link} size={args.size} "
        f"fullscreen={args.fullscreen} pid={__import__('os').getpid()}")

    def on_crash(kind, value, tb):
        import traceback
        log("CRASHED: " + "".join(traceback.format_exception(kind, value, tb)).strip())
        sys.__excepthook__(kind, value, tb)
    sys.excepthook = on_crash
    try:
        link = link_mod.open_link(args.link, args.port, args.host)
    except OSError as e:
        print(f"link: {e}", file=sys.stderr)
        link = link_mod.NullLink()
        link.status = f"no link ({e})"

    log(f"link: {link.status}")
    model = Model(link=link)

    def on_reconnect(snapshot=None):
        """The ceiling owns live state, so mirror it rather than pushing what the panel holds.
        A device that cannot answer `hello`/`state` gets the old behaviour: resend everything."""
        if snapshot and snapshot.get("values"):
            info = snapshot.get("info", {})
            log(f"link up: {link.status} — mirroring {info.get('name', 'the ceiling')} "
                f"(catalog {info.get('catalog', '?')}, session {info.get('session', '?')})")
        else:
            log(f"link up: {link.status} — no state to read; resending the panel's own")
        model.sync_from_device(snapshot)
    link.on_reconnect = on_reconnect
    link.on_report = model.apply_report

    app = QtWidgets.QApplication(sys.argv)

    # Ctrl+C and `kill` should end the panel cleanly. Qt's event loop runs in C++ and never gives
    # Python a chance to act on a signal, so a timer wakes the interpreter a few times a second.
    import signal

    def request_quit(signum, _frame):
        log(f"signal {signal.Signals(signum).name}: quitting")
        app.quit()
    signal.signal(signal.SIGINT, request_quit)
    signal.signal(signal.SIGTERM, request_quit)
    wake = QtCore.QTimer()
    wake.timeout.connect(lambda: None)
    wake.start(250)

    midi = None
    if not args.no_midi:
        midi = midi_in.MidiInput(model.apply, on_log=log)
        if not midi.start():
            log(f"controller: {midi.error} (will keep looking)")

    def midi_status():
        if midi is None or midi.port is None:
            return False, f"no controller ({midi.error if midi else 'disabled'})"
        return True, getattr(midi, "open_name", midi.port_name or "MPK mini 3")

    window = PanelWindow(model, link, midi_status)
    if args.heartbeat:
        beat = QtCore.QTimer(window)
        beat.timeout.connect(lambda: _touch(args.heartbeat))
        beat.start(1000)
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
    log(f"panel exiting: code {code}")
    if stress is not None:
        stress.set()
    if midi is not None:
        midi.close()
    link.close()
    return code


if __name__ == "__main__":
    sys.exit(main())

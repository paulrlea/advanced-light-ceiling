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
    ap.add_argument("--controller", choices=midi_in.CONTROLLER_PRESETS, default="mk3",
                    help="MIDI controller preset (default: mk3)")
    ap.add_argument("--midi-port", help="exact main MIDI input name; overrides preset device search")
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
    ap.add_argument("--dmx", choices=["off", "preview", "ola", "open-dmx"], default="off",
                    help="optional room lighting (preview never opens DMX hardware)")
    ap.add_argument("--dmx-serial", help="USB serial identity for the Open DMX adapter")
    ap.add_argument("--dmx-config", default=str(pathlib.Path.home() / ".lightceiling" / "dmx.json"),
                    help="fixture patch and room scenes JSON")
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

    room = None
    from midi_router import ModeRouter

    def toggle_midi_mode():
        if room is None:
            return
        if router.held - {("B", 6), ("B", 7)} or abs(router.pitch) > 0.0625:
            log("release pads and centre pitch wheel before changing MIDI mode")
            return
        room.midi_toggle.setChecked(not room.midi_enabled)

    router = ModeRouter(lambda: room is not None and room.midi_enabled,
                        toggle_midi_mode, model.apply,
                        lambda event: room.apply_midi(event) if room is not None else None,
                        available=lambda: room is not None)

    class MidiDelivery(QtCore.QObject):
        event = QtCore.Signal(object)

    delivery = MidiDelivery()
    # Route on the Qt thread so mode changes, pad ownership and UI actions are ordered.
    delivery.event.connect(router.send)

    midi = None
    if not args.no_midi:
        log(f"controller preset: {args.controller}")
        midi = midi_in.MidiInput(delivery.event.emit, mapping=midi_in.load_preset(args.controller),
                                 port_name=args.midi_port, on_log=log)
        if not midi.start():
            log(f"controller: {midi.error} (will keep looking)")

    def midi_status():
        if midi is None or midi.port is None:
            return False, f"no controller ({midi.error if midi else 'disabled'})"
        return True, getattr(midi, "open_name", midi.port_name or "MPK mini 3")

    window = PanelWindow(model, link, midi_status)
    if args.dmx != "off":
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
        from dmx.ui import RoomDialog
        try:
            room = RoomDialog(model, link, args.dmx_config, args.dmx, window, adapter_serial=args.dmx_serial)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            log(f"DMX disabled: invalid configuration: {exc}")
        if room is not None:
            room.hide()
            def open_room():
                if not room.midi_enabled:
                    toggle_midi_mode()
                else:
                    room.show()
            from ui import ModeBar
            bar = ModeBar(model, room.isVisible)
            bar.on_click = open_room
            bar.setFixedHeight(30)
            window.mode_bar_height = 30
            window.layout().addWidget(bar)
            window.room_summary = room.summary
            window.status.room_page = lambda: room.midi_page.currentText() if room.isVisible() else None
            room.visibility = lambda: (bar.update(), window.status.update())
            from PySide6 import QtGui
            shortcut = QtGui.QShortcut(QtGui.QKeySequence("F9"), window)
            shortcut.activated.connect(open_room)
            mode_shortcut = QtGui.QShortcut(QtGui.QKeySequence("F8"), window)
            mode_shortcut.setContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
            mode_shortcut.activated.connect(toggle_midi_mode)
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
    if room is not None:
        room.shutdown()
    link.close()
    return code


if __name__ == "__main__":
    sys.exit(main())

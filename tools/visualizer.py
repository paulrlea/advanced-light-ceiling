"""Live bar display for the Visualizer Teensy sketch (pyqtgraph).

  python tools/visualizer.py                 # L bars up, R bars down
  python tools/visualizer.py --duration 10   # close after 10 s and print frame/draw rates

Keys in the window:
  Up / Down      range -/+ 3 dB (smaller range = more contrast)
  [ / ]          gamma -/+ 0.25 (1 = linear in dB; higher = peaks stand out)
  Left / Right   release shorter / longer
  , / .          attack shorter / longer
  n              per-band normalization on / off (lifts always-quiet bands, tames always-loud bass)
  - / =          normalization averaging time shorter / longer
  d              reset tuning to firmware defaults
  c              calibrate noise floor (play silence first)
"""

import argparse
import threading
import time

import numpy as np
import pyqtgraph as pg
import serial
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from spectrum import find_port, open_quiet, read_exact


def parse_params(line):
    return {k: float(v) for k, v in (kv.split("=") for kv in line.split(":", 1)[1].split())}


def read_band_info(s):
    """Returns (band edges in Hz, tuning params dict) from the sketch's info block."""
    s.write(b"i")
    params = {}
    deadline = time.time() + 2
    while time.time() < deadline:
        line = s.readline().decode(errors="replace").strip()
        if line:
            print(line)
        if line.startswith("# params:"):
            params = parse_params(line)
        if line.startswith("# bands_hz:"):
            return np.array([float(v) for v in line.split(":", 1)[1].split()]), params
    raise TimeoutError("no band info from Teensy (is the Visualizer sketch running?)")


class CountingBars(pg.BarGraphItem):
    """BarGraphItem that counts actual repaints, so the draw rate is measured, not assumed."""

    def __init__(self, **opts):
        super().__init__(**opts)
        self.paints = 0

    def paint(self, p, *args):
        self.paints += 1
        super().paint(p, *args)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="serial port (default: auto-detect Teensy)")
    ap.add_argument("--duration", type=float, help="close after this many seconds and print rates")
    args = ap.parse_args()

    s = open_quiet(args.port or find_port())
    edges, params = read_band_info(s)
    nb = len(edges) - 1
    s.write(b"b")

    latest = {"L": np.zeros(nb), "R": np.zeros(nb), "ref": 0, "frames": 0}
    title_dirty = threading.Event()
    stop = threading.Event()

    def reader():
        # Binary band frames, interleaved with "# params: ..." lines echoed after each "set".
        tail = b""
        while not stop.is_set():
            try:
                b = s.read(1)
                if not b:
                    continue
                tail = (tail + b)[-9:]
                if tail == b"# params:":
                    params.update(parse_params("x:" + s.readline().decode(errors="replace")))
                    title_dirty.set()
                    continue
                if tail[-4:] != b"BND1":
                    continue
                n, ref = read_exact(s, 2)
                data = np.frombuffer(read_exact(s, 2 * n), dtype=np.uint8) / 255.0
                ref = ref - 256 if ref > 127 else ref  # int8 on the wire
                latest.update(L=data[:n], R=data[n:], ref=ref, frames=latest["frames"] + 1)
            except (TimeoutError, serial.SerialException):
                pass

    threading.Thread(target=reader, daemon=True).start()

    pg.setConfigOptions(antialias=False, background="#111", foreground="#aaa")
    app = pg.mkQApp("Teensy Visualizer")
    win = pg.GraphicsLayoutWidget(title="Teensy Visualizer")
    win.resize(1100, 600)
    plot = win.addPlot()
    plot.setMouseEnabled(False, False)
    plot.setMenuEnabled(False)
    plot.hideButtons()
    plot.setXRange(-0.6, nb - 0.4, padding=0)
    plot.setYRange(-1.02, 1.02, padding=0)

    x = np.arange(nb)
    brushes = [pg.mkBrush(QtGui.QColor.fromHsvF(0.7 * (1 - i / (nb - 1)), 0.85, 0.95)) for i in range(nb)]
    bars_l = CountingBars(x=x, height=np.zeros(nb), width=0.85, brushes=brushes, pen=None)
    bars_r = pg.BarGraphItem(x=x, y0=np.zeros(nb), height=np.zeros(nb), width=0.85, brushes=brushes, pen=None)
    bars_r.setOpacity(0.75)
    plot.addItem(bars_l)
    plot.addItem(bars_r)
    plot.addLine(y=0, pen=pg.mkPen("#444"))

    centers = np.sqrt(edges[:-1] * edges[1:])
    plot.getAxis("bottom").setTicks([[(i, f"{centers[i] / 1000:.1f}k" if centers[i] >= 1000 else f"{centers[i]:.0f}")
                                      for i in range(0, nb, 3)]])
    plot.getAxis("left").setTicks([[(0.5, "L"), (-0.5, "R")]])

    shown = {"frame": -1}
    rate = {"t": time.perf_counter(), "frames": 0, "paints": 0, "text": "measuring..."}
    start = dict(rate)

    def update():
        if latest["frames"] != shown["frame"]:
            shown["frame"] = latest["frames"]
            bars_l.setOpts(height=latest["L"])
            bars_r.setOpts(y0=-latest["R"], height=latest["R"])
        now = time.perf_counter()
        if now - rate["t"] >= 1:
            dt = now - rate["t"]
            rate["text"] = (f"AGC ref {latest['ref']:+d} dBFS  |  "
                            f"{(latest['frames'] - rate['frames']) / dt:.0f} frames/s from Teensy  |  "
                            f"{(bars_l.paints - rate['paints']) / dt:.0f} drawn/s")
            rate.update(t=now, frames=latest["frames"], paints=bars_l.paints)
            title_dirty.set()
        if title_dirty.is_set():
            title_dirty.clear()
            norm = f"norm {params['norm']:.2f} / {params['normtime']:.1f} s" if params["norm"] > 0 else "norm off"
            plot.setTitle(f"range {params['range']:.0f} dB  gamma {params['gamma']:.2f}  "
                          f"attack {params['attack']:.0f} ms  release {params['release']:.0f} ms  {norm}  |  {rate['text']}")

    timer = QtCore.QTimer()
    timer.setTimerType(QtCore.Qt.PreciseTimer)
    timer.timeout.connect(update)
    timer.start(2)

    def calibrate():
        s.write(b"c")
        print("calibrating noise floor (~2 s) - keep the input silent")

    QtGui.QShortcut(QtGui.QKeySequence("C"), win, activated=calibrate)

    limits = {"range": (6, 80), "gamma": (0.25, 6), "attack": (1, 500), "release": (12, 2000),
              "norm": (0, 1), "normtime": (0.5, 60)}

    def tune(name, step=None, factor=None):
        def apply():
            value = params[name] * factor if factor else params[name] + step
            params[name] = min(max(value, limits[name][0]), limits[name][1])
            s.write(f"set {name} {params[name]:.2f}\n".encode())
            title_dirty.set()
        return apply

    def toggle_norm():
        params["norm"] = 0.0 if params["norm"] > 0 else 1.0
        s.write(f"set norm {params['norm']:.2f}\n".encode())
        title_dirty.set()

    def reset_defaults():
        s.write(b"set defaults 0\n")  # the reader picks up the echoed params line

    for key, action in [
        ("Up", tune("range", step=-3)), ("Down", tune("range", step=3)),
        ("[", tune("gamma", step=-0.25)), ("]", tune("gamma", step=0.25)),
        ("Left", tune("release", factor=1 / 1.4)), ("Right", tune("release", factor=1.4)),
        (",", tune("attack", factor=1 / 1.5)), (".", tune("attack", factor=1.5)),
        ("N", toggle_norm),
        ("-", tune("normtime", factor=1 / 1.5)), ("=", tune("normtime", factor=1.5)),
        ("D", reset_defaults),
    ]:
        QtGui.QShortcut(QtGui.QKeySequence(key), win, activated=action)

    if args.duration:
        QtCore.QTimer.singleShot(int(args.duration * 1000), app.quit)

    win.show()
    app.exec()
    stop.set()
    s.write(b"a")

    if args.duration:
        dt = time.perf_counter() - start["t"]
        print(f"{latest['frames'] / dt:.1f} frames/s from Teensy, {bars_l.paints / dt:.1f} drawn/s over {dt:.1f} s")


if __name__ == "__main__":
    main()

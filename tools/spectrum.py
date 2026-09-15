"""PC-side measurement tool for the Teensy sketches.

  python tools/spectrum.py text              # print the Teensy's summary lines      (ADC_Check only)
  python tools/spectrum.py live              # live L/R spectrum plot                (ADC_Check only)
  python tools/spectrum.py raw [--no-plot]   # grab raw samples, analyze with numpy, save to captures/
                                             # (works with ADC_Check and Visualizer)
"""

import argparse
import datetime
import pathlib
import struct
import sys
import threading
import time

import numpy as np
import serial
from serial.tools import list_ports

TEENSY_VID = 0x16C0
FULL_SCALE = 2048.0  # peak counts of a full-scale 12-bit sine
VREF = 3.3


def find_port():
    ports = [p.device for p in list_ports.comports() if p.vid == TEENSY_VID]
    if not ports:
        sys.exit("No Teensy serial port found (is the ADC_Check sketch running?)")
    return ports[0]


def open_quiet(port):
    s = serial.Serial(port, timeout=1)
    s.write(b"q")
    time.sleep(0.3)
    s.reset_input_buffer()
    return s


def read_exact(s, n):
    data = bytearray()
    while len(data) < n:
        chunk = s.read(n - len(data))
        if not chunk:
            raise TimeoutError(f"timed out reading {n} bytes")
        data += chunk
    return bytes(data)


def sync_to(s, magic):
    window = b""
    deadline = time.time() + 3
    while time.time() < deadline:
        b = s.read(1)
        if not b:
            continue
        window = (window + b)[-len(magic):]
        if window == magic:
            return
    raise TimeoutError(f"no {magic!r} frame received")


def read_spectrum(s):
    sync_to(s, b"SPEC")
    bins, fs = struct.unpack("<Hf", read_exact(s, 6))
    db = np.frombuffer(read_exact(s, 8 * bins), dtype="<f4").reshape(2, bins)
    return fs, db


def read_raw(s):
    s.write(b"r")
    sync_to(s, b"RAW0")
    n, fs = struct.unpack("<Hf", read_exact(s, 6))
    x = np.frombuffer(read_exact(s, 4 * n), dtype="<u2").reshape(2, n).astype(float)
    return fs, x


def analyze(x, fs):
    n = len(x)
    w = np.hanning(n)
    ac = x - x.mean()
    mag = np.abs(np.fft.rfft(ac * w)) * 2 / w.sum()
    freqs = np.fft.rfftfreq(n, 1 / fs)
    db = 20 * np.log10(mag / FULL_SCALE + 1e-12)

    k = 3 + int(np.argmax(mag[3:-1]))
    a, b, c = db[k - 1], db[k], db[k + 1]
    p = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) else 0.0
    f0 = (k + p) * fs / n
    level = b - 0.25 * (a - c) * p

    power = mag ** 2
    lobe = lambda i: slice(max(i - 3, 3), i + 4)
    sig = power[lobe(k)].sum()
    total = power[3:].sum()
    sinad = 10 * np.log10(sig / (total - sig)) if total > sig else float("nan")

    harm = 0.0
    for h in range(2, 6):
        kh = int(round(h * f0 * n / fs))
        if kh + 3 < len(power):
            harm += power[lobe(kh)].sum()
    thd = 10 * np.log10(harm / sig) if harm > 0 else float("nan")

    return dict(freqs=freqs, db=db, f0=f0, level=level, sinad=sinad, thd=thd,
                enob=(sinad - 1.76) / 6.02, dc=x.mean(), vmin=x.min(), vmax=x.max(),
                rms=ac.std())


def cmd_text(args):
    s = serial.Serial(args.port, timeout=0.2)
    s.write(b"it")
    try:
        while True:
            line = s.readline()
            if line:
                print(line.decode(errors="replace"), end="")
    except KeyboardInterrupt:
        pass


def cmd_raw(args):
    s = open_quiet(args.port)
    fs, x = read_raw(s)
    s.write(b"t")

    out = pathlib.Path(__file__).resolve().parent.parent / "captures"
    out.mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = out / f"raw_{stamp}.csv"
    np.savetxt(path, x.T, fmt="%d", delimiter=",", header=f"fs={fs:.4f},L,R", comments="")

    print(f"fs = {fs:.2f} Hz, N = {x.shape[1]}, bin = {fs / x.shape[1]:.2f} Hz  -> {path}")
    results = {}
    for name, ch in zip("LR", x):
        r = analyze(ch, fs)
        results[name] = r
        clip = "  CLIPPING" if r["vmin"] <= 0 or r["vmax"] >= 4095 else ""
        print(f"{name}: dc {r['dc']:7.1f} ({r['dc'] * VREF / 4095:.3f} V)  "
              f"range {r['vmin']:.0f}..{r['vmax']:.0f}  ac {r['rms']:.1f} rms{clip}")
        print(f"   fundamental {r['f0']:9.2f} Hz  {r['level']:6.1f} dBFS  "
              f"SINAD {r['sinad']:5.1f} dB  THD {r['thd']:6.1f} dB  ENOB {r['enob']:4.1f} bits")

    if args.no_plot:
        return
    import matplotlib.pyplot as plt
    fig, (ax_t, ax_f) = plt.subplots(2, 1, figsize=(11, 7))
    t_ms = np.arange(x.shape[1]) / fs * 1000
    for name, ch in zip("LR", x):
        ax_t.plot(t_ms, ch * VREF / 4095, label=name, lw=0.8)
        ax_f.plot(results[name]["freqs"], results[name]["db"], label=name, lw=0.8)
    ax_t.set(xlabel="time (ms)", ylabel="V", ylim=(-0.1, VREF + 0.1), title=path.name)
    ax_f.set(xlabel="Hz", ylabel="dBFS", ylim=(-130, 5), xlim=(0, fs / 2))
    for ax in (ax_t, ax_f):
        ax.grid(alpha=0.3)
        ax.legend(loc="upper right")
    fig.tight_layout()
    plt.show()


def cmd_live(args):
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    s = open_quiet(args.port)
    s.write(b"b")
    latest = {}
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            try:
                latest["frame"] = read_spectrum(s)
            except (TimeoutError, serial.SerialException):
                pass

    threading.Thread(target=reader, daemon=True).start()
    while "frame" not in latest:
        time.sleep(0.05)
    fs, db = latest["frame"]
    freqs = np.arange(db.shape[1]) * fs / (2 * db.shape[1])

    fig, ax = plt.subplots(figsize=(11, 5))
    lines = [ax.plot(freqs, db[i], lw=0.8, label=n)[0] for i, n in enumerate("LR")]
    title = ax.set_title("")
    ax.set(xlabel="Hz", ylabel="dBFS", ylim=(-130, 5), xlim=(0, fs / 2))
    if args.log:
        ax.set_xscale("log")
        ax.set_xlim(20, fs / 2)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right")

    def update(_):
        fs, db = latest["frame"]
        peaks = []
        for i, n in enumerate("LR"):
            lines[i].set_ydata(db[i])
            k = 3 + int(np.argmax(db[i][3:]))
            peaks.append(f"{n}: {freqs[k]:.0f} Hz {db[i][k]:.1f} dBFS")
        title.set_text("   ".join(peaks))
        return lines

    anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)  # noqa: F841
    plt.show()
    stop.set()
    s.write(b"t")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="serial port (default: auto-detect Teensy)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("text")
    live = sub.add_parser("live")
    live.add_argument("--log", action="store_true", help="log frequency axis")
    raw = sub.add_parser("raw")
    raw.add_argument("--no-plot", action="store_true")
    args = ap.parse_args()
    args.port = args.port or find_port()
    {"text": cmd_text, "live": cmd_live, "raw": cmd_raw}[args.cmd](args)


if __name__ == "__main__":
    main()

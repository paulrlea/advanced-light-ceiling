"""Runs the effects/examples/Benchmark sketch on the Teensy and saves its report.

Flash the sketch first (it replaces the Visualizer sketch until you reflash that):
  arduino-cli compile --upload --fqbn teensy:avr:teensy41 --library effects effects/examples/Benchmark

Usage: python tools/benchmark.py [--out effects/benchmark.txt]
"""
import argparse
import pathlib
import sys
import time

import serial

from spectrum import find_port


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=pathlib.Path, help="also save the report here")
    ap.add_argument("--timeout", type=float, default=600, help="seconds to wait for the run to finish")
    args = ap.parse_args()

    port = find_port()
    lines = []
    with serial.Serial(port, timeout=1) as s:
        time.sleep(0.5)
        s.reset_input_buffer()
        s.write(b"r")
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            line = s.readline().decode(errors="replace").rstrip()
            if not line or line.startswith("# ready"):
                continue
            print(line, flush=True)
            lines.append(line)
            if line == "# done":
                break
        else:
            sys.exit("timed out before the benchmark finished (is the Benchmark sketch flashed?)")
    if args.out:
        args.out.write_text("\n".join(lines) + "\n")
        print(f"saved {args.out}")


if __name__ == "__main__":
    main()

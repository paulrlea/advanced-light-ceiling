"""Check the panel -> simulator control link end to end.

    python Control/panel/simlink_check.py

Starts the simulator with a control socket, drives it through the panel's model and SimLink the
way the MPK would, then reads the simulator's exit report to confirm what actually changed.
A window opens for a few seconds; it closes itself.
"""

import pathlib
import subprocess
import socket
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

ROOT = pathlib.Path(__file__).resolve().parents[2]
PORT = 5099
DURATION = 22

from link import SimLink  # noqa: E402
from midi_in import Decoder  # noqa: E402
from model import Model  # noqa: E402

import mido  # noqa: E402

failures = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{'  ' + detail if detail else ''}")
    if not ok:
        failures.append(label)


def wait_for_port(port, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def main():
    print(f"starting the simulator (builds the DLL first, {DURATION}s run)...")
    sim = subprocess.Popen(
        [sys.executable, str(ROOT / "sim" / "simulator.py"), "--source", "silence",
         "--duration", str(DURATION), "--control-port", str(PORT)],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if not wait_for_port(PORT, 40):
        sim.kill()
        print("  FAIL  simulator never opened the control port")
        return 1

    link = SimLink(port=PORT)
    model = Model(link=link)
    decoder = Decoder()

    def feed(kind, **kwargs):
        for event in decoder.decode(mido.Message(kind, **kwargs)):
            model.apply(event)

    # Pad A3 selects the third effect, as on the controller. Two taps: the first only arms
    # the preview, the second commits (see PANEL_PLAN -> Preview, not a live mirror).
    for _ in range(2):
        feed("note_on", channel=9, note=18, velocity=100)
        feed("note_off", channel=9, note=18, velocity=0)
    time.sleep(0.5)
    target = model.effect
    check("panel selected an effect", target.name == model.effects[2].name, target.name)

    # Turn K1 up 20 detents; the value should land on the model's own figure.
    for _ in range(20):
        feed("control_change", channel=0, control=16, value=1)
    first = model.page_settings()[0]
    time.sleep(0.8)

    # Joystick up: brightness boost, then release.
    feed("control_change", channel=0, control=82, value=127)
    time.sleep(0.4)
    boosted = model.setting("brightness", "global").value
    feed("control_change", channel=0, control=82, value=0)
    time.sleep(0.5)

    replies = link.poll()
    check("simulator accepted the commands", all(not r.startswith("err") for r in replies),
          next((r for r in replies if r.startswith("err")), f"{len(replies)} replies, all ok"))
    check("brightness boost was sent", boosted > 0.99, f"{boosted:g}")

    link.close()
    out = sim.communicate(timeout=DURATION + 30)[0]
    report = [line for line in out.splitlines() if line.startswith(("simulator:", "params:"))]
    print("  simulator said: " + " | ".join(report))
    check("simulator switched effect", f"effect '{target.name}'" in out, "")
    expected = f"{first.name}={first.value:g}"
    check(f"simulator applied {expected}", expected in out,
          next((line for line in report if line.startswith("params:")), "no params line"))

    print(f"\n{'all checks passed' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

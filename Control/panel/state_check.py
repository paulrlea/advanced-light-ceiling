"""Check that the panel mirrors a running ceiling, and survives it restarting underneath.

    python Control/panel/state_check.py

The ceiling owns live state (PANEL_PLAN -> Who owns what). The panel must adopt what is running
when it connects, and must never push its own values over a ceiling that restarted without it.
This drives the real Model and SimLink against two simulator runs; windows open and close
themselves. Takes about a minute, mostly the two DLL builds.
"""

import pathlib
import socket
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

PORT = 5093
SIM_SECONDS = 40
failures = []

from link import SimLink  # noqa: E402
from model import Model  # noqa: E402


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{'  ' + detail if detail else ''}")
    if not ok:
        failures.append(label)


def start_sim(*args):
    """A simulator holding the given state before the panel ever talks to it."""
    proc = subprocess.Popen([sys.executable, str(ROOT / "sim" / "simulator.py"), "--control-port",
                             str(PORT), *args, "--duration", str(SIM_SECONDS)], cwd=str(ROOT),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
            return proc
        except OSError:
            time.sleep(0.4)
    raise RuntimeError("the simulator never opened its control port")


def ask(*commands):
    """Run commands on the simulator directly, as a second controller would."""
    values = {}
    with socket.create_connection(("127.0.0.1", PORT), timeout=3) as conn:
        stream = conn.makefile("rw", newline="\n")
        for command in commands:
            stream.write(command + "\n")
            stream.flush()
            line = stream.readline().strip()
            while line.startswith("#") and not line.startswith("# end"):
                if line.startswith("# value"):
                    words = line.split()
                    values[words[2]] = float(words[3])
                line = stream.readline().strip()
    return values


def wait_for(predicate, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.2)
    return False


def stop(proc):
    proc.kill()
    proc.communicate(timeout=30)


def main():
    print("ceiling A: Bass ripple, threshold 0.5, brightness 0.4 — all set before the panel connects")
    sim = start_sim("--effect", "Bass ripple", "--set", "threshold=0.5")
    ask("set brightness 0.4")

    link = SimLink("127.0.0.1", PORT)
    model = Model(link=link)
    link.on_reconnect = lambda snapshot=None: model.sync_from_device(snapshot)

    check("mirrors the running effect", wait_for(lambda: model.effect.name == "Bass ripple"),
          model.effect.name)
    check("mirrors a parameter the panel never set",
          wait_for(lambda: abs(model.setting("threshold").value - 0.5) < 1e-3),
          f"threshold {model.setting('threshold').value:g}")
    check("mirrors brightness", abs(model.setting("brightness", "global").value - 0.4) < 1e-3,
          f"{model.setting('brightness', 'global').value:g}")
    first_session = model.device_session
    check("recorded the session id", bool(first_session), str(first_session))

    print("\nthe ceiling restarts as Pulse holding base=0.9; the panel's own default is 0.5")
    stop(sim)
    time.sleep(1.0)
    sim = start_sim("--effect", "Pulse", "--set", "base=0.9")

    check("adopts the restarted ceiling's effect", wait_for(lambda: model.effect.name == "Pulse"),
          model.effect.name)
    check("adopts its value instead of pushing the panel's",
          wait_for(lambda: abs(model.setting("base").value - 0.9) < 1e-3),
          f"base {model.setting('base').value:g}")
    check("sees a new session id", model.device_session != first_session,
          f"{first_session} -> {model.device_session}")
    check("says the ceiling restarted", "restart" in model.message.lower(), model.message)
    values = ask("state")
    check("the ceiling still holds its own value", abs(values.get("fx.base", -1) - 0.9) < 1e-3,
          f"ceiling fx.base {values.get('fx.base')}")

    print("\na panel whose catalog no longer matches the ceiling")
    model.catalog_hash = "deadbeef"
    link.pull()
    check("warns that the catalog is stale", wait_for(lambda: "stale" in model.message.lower(), 15),
          model.message)

    link.close()
    stop(sim)
    print(f"\n{'all checks passed' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

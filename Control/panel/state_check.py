"""Check how the panel and the ceiling agree on state when either one restarts.

    python Control/panel/state_check.py

The rule (PANEL_PLAN -> Keeping the two in step): whichever has been running longer holds the
state worth keeping. A freshly started panel adopts the running ceiling, so nothing jolts; a
ceiling that restarted mid-show is given back what the panel has been showing. A ceiling that
has just booted stays dark until a panel speaks, or until its wait times out.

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
SIM_SECONDS = 45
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
    """Run commands on the simulator directly, as a second controller would.

    Returns {"values": {...}, "info": "<the last hello line>"}.
    """
    values, info = {}, ""
    with socket.create_connection(("127.0.0.1", PORT), timeout=3) as conn:
        stream = conn.makefile("rw", newline="\n")
        for command in commands:
            stream.write(command + "\n")
            stream.flush()
            line = stream.readline().strip()
            if line.startswith("# device"):
                info = line
            if command not in ("state", "list"):   # only those two run to "# end"
                continue
            while not line.startswith("# end"):
                if line.startswith("# value"):
                    words = line.split()
                    values[words[2]] = float(words[3])
                elif line.startswith("# selected"):
                    values["selected"] = " ".join(line.split()[3:])
                line = stream.readline().strip()
    return {"values": values, "info": info}


def wait_for(predicate, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.2)
    return False


def stop(proc, wait=False):
    """Returns the simulator's output; `wait` lets it exit on its own so the output is complete."""
    if not wait:
        proc.kill()
    return proc.communicate(timeout=60)[0]


def dark_window(output):
    """Seconds the ceiling stayed dark at boot, from its own report."""
    line = next((l for l in output.splitlines() if l.startswith("boot: dark for")), "")
    try:
        return float(line.split("dark for")[1].split("s,")[0])
    except (IndexError, ValueError):
        return None


def main():
    print("a ceiling boots with no panel: Bass ripple, threshold 0.5")
    sim = start_sim("--effect", "Bass ripple", "--set", "threshold=0.5")
    first = ask("hello")                      # the very first contact it has had
    waiting_field = next((part.strip() for part in first["info"].split("|") if "waiting" in part), first["info"])
    check("boots dark, waiting for a panel", "waiting 1" in first["info"], waiting_field)
    ask("set brightness 0.4")

    print("\na panel starts fresh against it: the ceiling has been up longer, so the panel adopts it")
    link = SimLink("127.0.0.1", PORT)
    model = Model(link=link)
    link.on_reconnect = lambda snapshot=None: model.sync_from_device(snapshot)

    check("adopts the running effect", wait_for(lambda: model.effect.name == "Bass ripple"),
          model.effect.name)
    check("adopts a parameter the panel never set",
          wait_for(lambda: abs(model.setting("threshold").value - 0.5) < 1e-3),
          f"threshold {model.setting('threshold').value:g}")
    check("adopts brightness", abs(model.setting("brightness", "global").value - 0.4) < 1e-3,
          f"{model.setting('brightness', 'global').value:g}")
    first_session = model.device_session
    check("recorded the session id", bool(first_session), str(first_session))

    # The show runs: someone turns a knob on the panel.
    # Bass ripple now caps threshold at 0.5; use a distinct, valid value so this
    # checks restoration rather than failing on the engine's correct clamping.
    model.setting("threshold").value = 0.3
    link.set("fx.threshold", 0.3)
    time.sleep(0.6)

    print("\nthe ceiling restarts mid-show as Pulse: the panel has been up longer, so it resends its own")
    stop(sim)
    time.sleep(1.0)
    sim = start_sim("--effect", "Pulse", "--set", "base=0.9")

    check("the panel keeps showing what it was showing",
          wait_for(lambda: model.device_session not in (None, first_session)) and model.effect.name == "Bass ripple",
          model.effect.name)
    check("says it resent the state", "resent" in model.message.lower(), model.message)
    restored = wait_for(lambda: ask("state")["values"].get("selected") == "Bass ripple", 20)
    check("the restarted ceiling is back on the panel's effect", restored,
          ask("state")["values"].get("selected", "?"))
    check("and back on the panel's value (not its own 0.9)",
          wait_for(lambda: abs(ask("state")["values"].get("fx.threshold", -1) - 0.3) < 1e-3, 15),
          f"ceiling fx.threshold {ask('state')['values'].get('fx.threshold')}")

    print("\na panel whose catalog no longer matches the ceiling")
    model.catalog_hash = "deadbeef"
    link.pull()
    check("warns that the catalog is stale", wait_for(lambda: "stale" in model.message.lower(), 15),
          model.message)

    print("\nhow long that restarted ceiling was dark, with a panel already running")
    link.close()
    dark = dark_window(stop(sim, wait=True))
    check("dark for well under a second before the panel answered", dark is not None and dark < 1.0,
          f"{dark:.2f}s" if dark is not None else "no boot line in the simulator's output")

    print(f"\n{'all checks passed' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

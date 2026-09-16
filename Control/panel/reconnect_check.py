"""Check that the panel survives a link, or a controller, that goes away and comes back.

    python Control/panel/reconnect_check.py

Uses a stand-in server rather than the simulator, so it needs nothing else running.
"""
import pathlib
import socket
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from link import SimLink  # noqa: E402
from midi_in import MidiInput  # noqa: E402

failures = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{'  ' + detail if detail else ''}")
    if not ok:
        failures.append(label)


class FakeCeiling:
    """Accepts one connection at a time and records the lines it receives.

    Binds a port the OS picks: a fixed one can still be held by a listener from a previous run,
    which silently swallows the connection (that cost half an hour once).
    """

    def __init__(self, port=0):
        self.lines = []
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform != "win32":
            # Linux holds a just-closed port in TIME_WAIT, so rebinding it needs this. Windows
            # doesn't, and there it lets a stale listener keep swallowing connections.
            self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", port))
        self.port = self.server.getsockname()[1]
        self.server.listen(1)
        self.server.settimeout(0.5)
        self.stop = threading.Event()
        self.connections = 0
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.connections += 1
            with conn:
                conn.settimeout(0.5)
                while not self.stop.is_set():
                    try:
                        data = conn.recv(4096)
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    if not data:
                        break
                    for line in data.decode().splitlines():
                        self.lines.append(line)
                        try:
                            conn.sendall(b"ok\n")
                        except OSError:
                            break

    def close(self):
        self.stop.set()
        self.server.close()


def main():
    print("link reconnection:")
    ceiling = FakeCeiling()
    port = ceiling.port
    link = SimLink(port=port)
    link.set("fx.hue", 0.5)
    time.sleep(1.0)
    check("sends while connected", "set fx.hue 0.5" in ceiling.lines, str(ceiling.lines))

    ceiling.close()                                  # the ceiling goes away
    time.sleep(0.5)
    link.set("fx.hue", 0.7)
    time.sleep(1.0)
    check("notices the link dropped", not link.connected, link.status)
    check("panel keeps running", link._thread.is_alive())

    ceiling = FakeCeiling(port)                      # ...and comes back on the same port
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not link.connected:
        time.sleep(0.2)
    check("reconnects on its own", link.connected, link.status)
    link.set("fx.hue", 0.9)
    time.sleep(0.6)
    check("sends again after reconnecting", "set fx.hue 0.9" in ceiling.lines,
          str(ceiling.lines[-3:]))
    # The link then syncs by asking the ceiling what it runs; the stand-in only answers "ok", so
    # the full handshake is state_check.py's job (it needs the real simulator).
    check("asks the ceiling for its state after reconnecting",
          "hello" in ceiling.lines and "state" in ceiling.lines, str(ceiling.lines[:3]))
    link.close()
    ceiling.close()

    print("controller reconnection:")
    midi = MidiInput(lambda _event: None, port_name="no such device")
    started = midi.start()
    check("start() reports no controller", not started, str(midi.error))
    time.sleep(0.5)
    check("the reader thread keeps looking", midi._thread.is_alive())
    midi.close()
    time.sleep(0.3)
    check("close() stops it", not midi._thread.is_alive())

    print(f"\n{'all checks passed' if not failures else str(len(failures)) + ' FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

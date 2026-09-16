"""Links to whatever is running the lights.

Commands are coalesced: only the newest value per setting is sent, at most SEND_HZ times a
second. A knob spin or a joystick sweep therefore can't flood the Teensy (see PANEL_PLAN.md).

SEND_HZ also sets how long a knob turn waits before it leaves the panel, so it's a latency
floor: 60/s costs a few hundred bytes a second more and halves the wait.
"""

import threading
import time

SEND_HZ = 60
TEENSY_VID = 0x16C0


class Outbox:
    """Coalescing queue: one line per setting per flush, in the order they were first queued.

    Order matters. Selecting an effect is followed by that effect's values, and if the values
    overtook the `effect` line they would land on the old effect.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._values = {}           # name -> newest value
        self._order = []            # ("set", name) or ("cmd", text)

    def set(self, name, value):
        with self._lock:
            if name not in self._values:
                self._order.append(("set", name))
            self._values[name] = value

    def command(self, text):
        with self._lock:
            self._order.append(("cmd", text))

    def take(self):
        with self._lock:
            lines = []
            for kind, item in self._order:
                if kind == "set":
                    lines.append(f"set {item} {self._values[item]:g}")
                else:
                    lines.append(item)
            self._values.clear()
            self._order.clear()
        return lines


class NullLink:
    """No hardware: keeps the last commands so the panel can be run and tested on its own."""

    name = "none"

    def __init__(self, log_size=200):
        self.log = []
        self.log_size = log_size
        self.values = {}
        self.connected = True
        self.status = "no link (dry run)"

    def _record(self, text):
        self.log.append((time.monotonic(), text))
        del self.log[:-self.log_size]

    def set(self, name, value):
        self.values[name] = value
        self._record(f"set {name} {value:g}")

    def select_effect(self, index):
        self._record(f"effect {index}")

    def save(self):
        self._record("save")

    def poll(self):
        return []

    def close(self):
        pass


class TeensyLink:
    """USB serial to the Teensy. Sends `set <name> <value>` lines from its own thread."""

    name = "teensy"

    def __init__(self, port=None, send_hz=SEND_HZ):
        import serial
        from serial.tools import list_ports
        if port is None:
            ports = [p.device for p in list_ports.comports() if p.vid == TEENSY_VID]
            if not ports:
                raise OSError("no Teensy serial port found")
            port = ports[0]
        self.port_name = port
        self.serial = serial.Serial(port, timeout=0.2)
        self.serial.write(b"q")                 # quiet: no band stream while we talk
        time.sleep(0.2)
        self.serial.reset_input_buffer()
        self.connected = True
        self.status = f"teensy on {port}"
        self.log = []
        self.replies = []
        self.sent = 0
        self.outbox = Outbox()
        self._stop = threading.Event()
        self._interval = 1.0 / send_hz
        self._thread = threading.Thread(target=self._run, daemon=True, name="teensy-link")
        self._thread.start()

    def set(self, name, value):
        self.outbox.set(name, value)

    def select_effect(self, index):
        self.outbox.command(f"effect {int(index)}")

    def save(self):
        self.outbox.command("save")

    def _run(self):
        while not self._stop.is_set():
            for line in self.outbox.take():
                try:
                    self.serial.write((line + "\n").encode())
                    self.sent += 1
                except OSError as e:
                    self.connected = False
                    self.status = f"serial error: {e}"
                    return
            try:
                while self.serial.in_waiting:
                    reply = self.serial.readline().decode(errors="replace").strip()
                    if reply:
                        self.replies.append(reply)
                        del self.replies[:-50]
            except OSError:
                pass
            time.sleep(self._interval)

    def poll(self):
        out, self.replies = self.replies, []
        return out

    def close(self):
        self._stop.set()
        time.sleep(self._interval)
        try:
            self.serial.close()
        except OSError:
            pass


class SimLink:
    """The simulator's control socket (sim/control_server.py): the same commands as the Teensy,
    over TCP, so effect control can be built before the LED firmware exists."""

    name = "sim"

    def __init__(self, host="127.0.0.1", port=5051, send_hz=SEND_HZ):
        import socket
        self.address = (host, port)
        self.socket = socket.create_connection(self.address, timeout=3)
        self.socket.settimeout(1.0)
        self.connected = True
        self.status = f"simulator at {host}:{port}"
        self.replies = []
        self.sent = 0
        self._buffer = b""
        self.outbox = Outbox()
        self._stop = threading.Event()
        self._interval = 1.0 / send_hz
        self._thread = threading.Thread(target=self._run, daemon=True, name="sim-link")
        self._thread.start()

    def set(self, name, value):
        self.outbox.set(name, value)

    def select_effect(self, index):
        self.outbox.command(f"effect {int(index)}")

    def save(self):
        self.outbox.command("save")            # the simulator has nothing to save; it replies err

    def _run(self):
        import socket
        while not self._stop.is_set():
            for line in self.outbox.take():
                try:
                    self.socket.sendall((line + "\n").encode())
                    self.sent += 1
                except OSError as e:
                    self.connected = False
                    self.status = f"simulator link lost: {e}"
                    return
            try:
                self._buffer += self.socket.recv(4096)
                while b"\n" in self._buffer:
                    raw, _, self._buffer = self._buffer.partition(b"\n")
                    self.replies.append(raw.decode(errors="replace"))
                    del self.replies[:-50]
            except socket.timeout:
                pass
            except OSError as e:
                self.connected = False
                self.status = f"simulator link lost: {e}"
                return
            time.sleep(self._interval)

    def poll(self):
        out, self.replies = self.replies, []
        return out

    def close(self):
        self._stop.set()
        time.sleep(self._interval)
        try:
            self.socket.close()
        except OSError:
            pass


def open_link(kind, port=None, host="127.0.0.1"):
    if kind == "teensy":
        return TeensyLink(port)
    if kind == "sim":
        return SimLink(host, int(port or 5051))
    return NullLink()

"""Links to whatever is running the lights.

Commands are coalesced: only the newest value per setting is sent, at most SEND_HZ times a
second. A knob spin or a joystick sweep therefore can't flood the Teensy (see PANEL_PLAN.md).
"""

import threading
import time

SEND_HZ = 30
TEENSY_VID = 0x16C0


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
        self._pending = {}                      # name -> value, newest wins
        self._once = []                         # commands that must not be coalesced
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._interval = 1.0 / send_hz
        self._thread = threading.Thread(target=self._run, daemon=True, name="teensy-link")
        self._thread.start()

    def set(self, name, value):
        with self._lock:
            self._pending[name] = value

    def select_effect(self, index):
        with self._lock:
            self._once.append(f"effect {int(index)}")

    def save(self):
        with self._lock:
            self._once.append("save")

    def _run(self):
        while not self._stop.is_set():
            with self._lock:
                batch = [f"set {n} {v:g}" for n, v in self._pending.items()]
                batch += self._once
                self._pending.clear()
                self._once.clear()
            for line in batch:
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


def open_link(kind, port=None):
    if kind == "teensy":
        return TeensyLink(port)
    return NullLink()

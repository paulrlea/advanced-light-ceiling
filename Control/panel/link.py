"""Links to whatever is running the lights.

Commands are coalesced: only the newest value per setting is sent, at most SEND_HZ times a
second. A knob spin or a joystick sweep therefore can't flood the Teensy (see PANEL_PLAN.md).

SEND_HZ also sets how long a knob turn waits before it leaves the panel, so it's a latency
floor: 60/s costs a few hundred bytes a second more and halves the wait.
"""

import threading
import time

SEND_HZ = 60
RETRY_S = 0.5               # between reconnection attempts. A ceiling that has just booted
                            # stays dark until a panel answers it, so this sets how long a
                            # room is dark after a reboot (PANEL_PLAN -> Keeping the two in step)
# The socket read timeout gates the whole send loop, so it has to be short: at 1 s, a command
# waited up to a second for the *reply* to the previous one before going out.
READ_TIMEOUT_S = 0.005
TEENSY_VID = 0x16C0


def _poll_dmx(link):
    """Optional bounded polling: no cue traffic for existing panel clients."""
    now = time.monotonic()
    wanted = getattr(link, "on_dmx", None) is not None or getattr(link, "on_live", None) is not None
    if wanted and now >= getattr(link, "_dmx_due", 0):
        points = getattr(link, "dmx_points", None) if link.name == "teensy" else None
        command = "dmx" + (" " + " ".join(f"{v:.1f}" for point in points for v in point) if points else "")
        link.outbox.command(command)
        link._dmx_due = now + 0.5  # at most one outstanding; retry if a reply was dropped


def _dmx_reply(link, reply):
    if reply.startswith("# dmx "):
        link._dmx_due = time.monotonic() + 0.025
        for name in ("on_dmx", "on_live"):     # room lighting, then the live block
            callback = getattr(link, name, None)
            if callback is not None:
                try:
                    callback(reply)
                except Exception:               # a bad cue must never kill the link thread
                    pass
        return True
    return False


def _report(link, reply):
    """`# report <setting> <value>`: a value the device changed by itself (see control_server)."""
    words = reply.split()
    if len(words) >= 4 and link.on_report is not None:
        try:
            link.on_report(words[2], float(words[3]))
        except Exception:                       # a bad report must never kill the link thread
            pass


def _announce(link, snapshot=None):
    """A link came up. main.py points this at Model.sync_from_device: the ceiling owns live state,
    so the panel mirrors what is running instead of pushing what it happens to remember."""
    if link.on_reconnect is not None:
        try:
            link.on_reconnect(snapshot)
        except Exception:                       # a sync must never kill the link thread
            pass


class DeviceSync:
    """Collects the replies to `hello` + `state` into a picture of what the ceiling is running.

    Anything else on the wire (command acknowledgements, the Teensy's own chatter) is ignored, so
    this can read the same stream the rest of the panel sees.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self.info = {}
        self.values = {}
        self.selected = None
        self.saved = None
        self.done = False

    def feed(self, line):
        line = line.strip()
        if line.startswith("# device"):
            for part in line[len("# device"):].split("|"):
                words = part.split()
                if len(words) == 1 and "name" not in self.info:
                    self.info["name"] = words[0]
                elif len(words) >= 2:
                    self.info[words[0]] = " ".join(words[1:])
        elif line.startswith("# selected"):
            words = line.split()
            if len(words) >= 3 and words[2].isdigit():
                self.selected = int(words[2])
        elif line.startswith("# value"):
            words = line.split()
            if len(words) >= 4:
                try:
                    self.values[words[2]] = float(words[3])
                except ValueError:
                    pass
        elif line.startswith("# saved"):
            self.saved = line.split(maxsplit=2)[-1]
        elif line.startswith("# end"):
            self.done = True

    def snapshot(self):
        return dict(info=dict(self.info), values=dict(self.values), selected=self.selected,
                    saved=self.saved)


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

    def latest_command(self, key, text):
        """Coalesce replaceable preview snapshots while retaining command order."""
        key = ("latest", key)
        with self._lock:
            if key not in self._values:
                self._order.append(("latest", key))
            self._values[key] = text

    def take(self):
        with self._lock:
            lines = []
            for kind, item in self._order:
                if kind == "set":
                    lines.append(f"set {item} {self._values[item]:g}")
                elif kind == "latest":
                    lines.append(self._values[item])
                else:
                    lines.append(item)
            self._values.clear()
            self._order.clear()
        return lines


class NullLink:
    """No hardware: keeps the last commands so the panel can be run and tested on its own."""

    name = "none"

    def __init__(self, log_size=200):
        self.on_reconnect = None
        self.on_report = None
        self.device = None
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

    def trigger(self, down, velocity=1.0):
        self._record(f"trigger 1 {velocity:.2f}" if down else "trigger 0")

    def save(self):
        self._record("save")

    def pull(self):
        pass                                    # nothing to mirror in a dry run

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
            port = ports[0] if ports else None
        self.port_name = port
        self.serial = None
        self.connected = False
        self.status = "no teensy - waiting"
        try:                                    # the Teensy may still be booting; the thread retries
            if port is None:
                raise OSError("no Teensy serial port found")
            self.serial = serial.Serial(port, timeout=0.2)
            self.serial.write(b"q")             # quiet: no band stream while we talk
            time.sleep(0.2)
            self.serial.reset_input_buffer()
            self.connected = True
            self.status = f"teensy on {port}"
        except OSError as e:
            self.status = f"teensy: {e}"
        self.log = []
        self.replies = []
        self.sent = 0
        self.outbox = Outbox()
        self.device = None                      # last hello/state snapshot
        self._sync = DeviceSync()
        self.on_reconnect = None                # set by main.py; see _announce
        self.on_report = None                   # set by main.py; see _report
        self._stop = threading.Event()
        self._interval = 1.0 / send_hz
        self._thread = threading.Thread(target=self._run, daemon=True, name="teensy-link")
        self._thread.start()
        if self.connected:
            self.pull()                         # mirror the ceiling before touching anything

    def set(self, name, value):
        self.outbox.set(name, value)

    def select_effect(self, index):
        self.outbox.command(f"effect {int(index)}")

    def trigger(self, down, velocity=1.0):
        # A command, not a coalesced setting: press and release must both arrive, in order.
        self.outbox.command(f"trigger 1 {velocity:.2f}" if down else "trigger 0")

    def save(self):
        self.outbox.command("save")

    def pull(self):
        """Ask what the ceiling is running; the answer arrives as replies (see _handle_reply)."""
        self._sync.reset()
        self.outbox.command("hello")
        self.outbox.command("state")

    def _handle_reply(self, reply):
        if _dmx_reply(self, reply):
            return
        self.replies.append(reply)
        del self.replies[:-50]
        if reply.startswith("# report"):
            _report(self, reply)
            return
        self._sync.feed(reply)
        if self._sync.done:
            self.device = self._sync.snapshot()
            self._sync.reset()
            _announce(self, self.device)

    def _run(self):
        buffer = b""
        while not self._stop.is_set():
            if not self.connected:
                buffer = b""
                if not self._reopen():
                    continue
            _poll_dmx(self)
            for line in self.outbox.take():
                try:
                    self.serial.write((line + "\n").encode())
                    self.sent += 1
                except OSError as e:
                    self._drop(f"serial error: {e}")
                    break
            try:
                while self.connected and self.serial.in_waiting:
                    buffer += self.serial.read(self.serial.in_waiting)
                    while b"\n" in buffer:
                        raw, _, buffer = buffer.partition(b"\n")
                        reply = raw.decode(errors="replace").strip()
                        if reply:
                            self._handle_reply(reply)
                    if len(buffer) > 16384:
                        buffer = b""  # malformed/binary stream must not grow indefinitely
            except OSError as e:
                self._drop(f"serial error: {e}")
            time.sleep(self._interval)

    def _drop(self, why):
        self.connected = False
        self.status = why
        self.outbox.take()                  # stale values must not arrive after a reconnect

    def _reopen(self):
        """The Teensy comes and goes (reflashing, a pulled cable): find it again and carry on."""
        import serial
        from serial.tools import list_ports
        self._stop.wait(RETRY_S)
        if self._stop.is_set():
            return False
        try:
            if self.serial is not None:
                self.serial.close()
        except OSError:
            pass
        ports = [q.device for q in list_ports.comports() if q.vid == TEENSY_VID]
        port = self.port_name if self.port_name in ports else (ports[0] if ports else None)
        if port is None:
            self.status = "no teensy â€” waiting"
            return False
        try:
            self.serial = serial.Serial(port, timeout=0.2)
            self.serial.write(b"q")
        except OSError as e:
            self.status = f"teensy on {port}: {e}"
            return False
        self.port_name = port
        self.connected = True
        self.status = f"teensy on {port}"
        self.pull()                             # _handle_reply announces once the answer is in
        return True

    def poll(self):
        out, self.replies = self.replies, []
        return out

    def close(self):
        self._stop.set()
        time.sleep(self._interval)
        try:
            if self.serial is not None:
                self.serial.close()
        except OSError:
            pass


class SimLink:
    """The simulator's control socket (sim/control_server.py): the same commands as the Teensy,
    over TCP, so effect control can be built before the LED firmware exists.

    It reconnects on its own. The simulator gets closed and restarted constantly, and a panel
    that had to be restarted with it looked exactly like a frozen panel."""

    name = "sim"

    def send_fixture_preview(self, frame, config):
        """Simulator-only visual bridge; never forwarded to the Teensy."""
        if not self.connected:
            return
        import json
        patch = {key: config[key] for key in ("version", "universe", "hz", "fixtures")}
        patch["scenes"] = {}
        payload = json.dumps(dict(frame=list(frame), config=patch), separators=(",", ":"))
        self.outbox.latest_command("fixtures", "dmxpreview " + payload)

    def __init__(self, host="127.0.0.1", port=5051, send_hz=SEND_HZ):
        import socket
        self.address = (host, port)
        self.socket = None
        self.connected = False
        self.status = f"simulator at {host}:{port} - connecting"
        try:                                    # the simulator may not be up yet; the thread retries
            self.socket = socket.create_connection(self.address, timeout=3)
            self.socket.settimeout(READ_TIMEOUT_S)
            self.connected = True
            self.status = f"simulator at {host}:{port}"
        except OSError:
            pass
        self.replies = []
        self.sent = 0
        self._buffer = b""
        self.outbox = Outbox()
        self.device = None                      # last hello/state snapshot
        self._sync = DeviceSync()
        self.on_reconnect = None                # set by main.py; see _announce
        self.on_report = None                   # set by main.py; see _report
        self._stop = threading.Event()
        self._interval = 1.0 / send_hz
        self._thread = threading.Thread(target=self._run, daemon=True, name="sim-link")
        self._thread.start()
        if self.connected:
            self.pull()                         # mirror the simulator before touching anything

    def set(self, name, value):
        self.outbox.set(name, value)

    def select_effect(self, index):
        self.outbox.command(f"effect {int(index)}")

    def trigger(self, down, velocity=1.0):
        # A command, not a coalesced setting: press and release must both arrive, in order.
        self.outbox.command(f"trigger 1 {velocity:.2f}" if down else "trigger 0")

    def save(self):
        self.outbox.command("save")            # the simulator has nothing to save; it replies err

    def pull(self):
        """Ask what the simulator is running; the answer arrives as replies (see _handle_reply)."""
        self._sync.reset()
        self.outbox.command("hello")
        self.outbox.command("state")

    def _handle_reply(self, reply):
        if _dmx_reply(self, reply):
            return
        self.replies.append(reply)
        del self.replies[:-50]
        if reply.startswith("# report"):
            _report(self, reply)
            return
        self._sync.feed(reply)
        if self._sync.done:
            self.device = self._sync.snapshot()
            self._sync.reset()
            _announce(self, self.device)

    def _run(self):
        import socket
        while not self._stop.is_set():
            if not self.connected and not self._reconnect():
                continue
            _poll_dmx(self)
            for line in self.outbox.take():
                try:
                    self.socket.sendall((line + "\n").encode())
                    self.sent += 1
                except OSError as e:
                    self._drop(e)
                    break
            try:
                if self.connected:
                    chunk = self.socket.recv(4096)
                    if not chunk:
                        raise OSError("closed by the simulator")
                    self._buffer += chunk
                    while b"\n" in self._buffer:
                        raw, _, self._buffer = self._buffer.partition(b"\n")
                        self._handle_reply(raw.decode(errors="replace"))
            except socket.timeout:
                pass
            except OSError as e:
                self._drop(e)
            time.sleep(self._interval)

    def _drop(self, error):
        self.connected = False
        self.status = f"simulator link lost: {error}"
        self._buffer = b""
        self.outbox.take()
        try:
            if self.socket is not None:
                self.socket.close()
        except OSError:
            pass

    def _reconnect(self):
        import socket
        self._stop.wait(RETRY_S)
        if self._stop.is_set():
            return False
        host, port = self.address
        try:
            self.socket = socket.create_connection(self.address, timeout=2)
            self.socket.settimeout(READ_TIMEOUT_S)
        except OSError:
            self.status = f"simulator at {host}:{port} â€” reconnecting"
            return False
        self.connected = True
        self.status = f"simulator at {host}:{port}"
        self.pull()                             # _handle_reply announces once the answer is in
        return True

    def poll(self):
        out, self.replies = self.replies, []
        return out

    def close(self):
        self._stop.set()
        time.sleep(self._interval)
        try:
            if self.socket is not None:
                self.socket.close()
        except OSError:
            pass


def open_link(kind, port=None, host="127.0.0.1"):
    if kind == "teensy":
        return TeensyLink(port)
    if kind == "sim":
        return SimLink(host, int(port or 5051))
    return NullLink()

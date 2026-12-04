"""The simulator as the ceiling's controller: drives the Teensy LED firmware over USB serial in place
of the control panel's Potato, and takes the Teensy's band stream as its audio.

The Teensy's serial port can only be open in one program, so this one connection carries both
directions at once: the panel's text commands go out (Control/PANEL_PLAN.md -> What the panel
sends), and the replies come back interleaved with the BND1 band frames the simulator renders from.

    link = CeilingLink()            # finds the Teensy by USB VID, reconnects by itself
    link.set("fx.speed", 1.2)       # coalesced: only the newest value per setting goes out
    link.command("effect 3")
    link.events                     # ("sync", snapshot) / ("status", text) / ("error", line)
    source = LinkSource(link)       # the band stream, as a simulator audio source

Commands go out at most SEND_HZ times a second, exactly as the panel's TeensyLink sends them.
"""

import collections
import pathlib
import sys
import threading
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Control" / "panel"))
from link import RETRY_S, SEND_HZ, TEENSY_VID, DeviceSync, Outbox  # noqa: E402

import sources  # noqa: E402

MAGIC = b"BND1"
MAX_TEXT = 4096  # a text line longer than this is noise; drop it


class _Sync(DeviceSync):
    """DeviceSync, plus the palette the effect is actually drawing with."""

    def reset(self):
        super().reset()
        self.active_palette = None

    def feed(self, line):
        if line.startswith("# active_palette"):
            words = line.split()
            if len(words) >= 3 and words[2].isdigit():
                self.active_palette = int(words[2])
            return
        super().feed(line)

    def snapshot(self):
        snap = super().snapshot()
        snap["active_palette"] = self.active_palette
        return snap


class CeilingLink:
    """USB serial to the Teensy LED firmware (Visualizer.ino), from its own thread."""

    def __init__(self, port=None):
        self.port_name = port
        self.serial = None
        self.connected = False
        self.status = "looking for the Teensy"
        self.outbox = Outbox()
        self.events = collections.deque()       # drained by the simulator's Qt thread
        self.frames = collections.deque(maxlen=sources.MAX_BACKLOG)
        self.recording = None                   # a list while LinkSource records
        self.device = None                      # the last hello + state snapshot
        self.sent = 0
        self._sync = _Sync()
        self._buffer = bytearray()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="ceiling-link")
        self._thread.start()

    # -- what the simulator calls ---------------------------------------------------------
    def set(self, name, value):
        self.outbox.set(name, value)

    def command(self, text):
        if text.startswith("striptest "):
            self.outbox.latest_command("striptest", text)
        else:
            self.outbox.command(text)

    def pull(self):
        """Ask what the ceiling is running; the answer arrives as a ("sync", snapshot) event."""
        self._sync.reset()
        self.command("hello")
        self.command("state")

    def close(self):
        self._stop.set()
        self._thread.join(timeout=1.0)
        if self.serial is not None:
            try:
                # Stop an output-only diagnostic even if its queued stop was not sent yet.
                self.serial.write(b"striptest off\nq")
                self.serial.close()
            except OSError:
                pass

    # -- the link thread ------------------------------------------------------------------
    def _event(self, *event):
        self.events.append(event)

    def _set_status(self, text):
        self.status = text
        self._event("status", text)

    def _run(self):
        next_send = 0.0
        while not self._stop.is_set():
            if not self.connected and not self._open():
                self._stop.wait(RETRY_S)
                continue
            try:
                now = time.perf_counter()
                if now >= next_send:                # commands at the panel's rate...
                    next_send = now + 1.0 / SEND_HZ
                    for line in self.outbox.take():
                        self.serial.write((line + "\n").encode())
                        self.sent += 1
                waiting = self.serial.in_waiting    # ...band frames as soon as they arrive
                if waiting:
                    self._feed(self.serial.read(waiting))
            except OSError as e:
                self._drop(f"serial error: {e}")
                continue
            time.sleep(0.002)

    def _open(self):
        import serial
        from serial.tools import list_ports
        ports = [p.device for p in list_ports.comports() if p.vid == TEENSY_VID]
        port = self.port_name if self.port_name in ports else (ports[0] if ports else None)
        if port is None:
            self._set_status("no Teensy found - waiting")
            return False
        try:
            self.serial = serial.Serial(port, timeout=0)
            self.serial.write(b"q")                 # quiet while the old output drains
            time.sleep(0.2)
            self.serial.reset_input_buffer()
            self.serial.write(b"b")                 # band frames, interleaved with the replies
        except OSError as e:
            self._set_status(f"{port}: {e}")
            return False
        self.port_name = port
        self._buffer.clear()
        self.connected = True
        self._set_status(f"connected on {port}")
        self.pull()
        return True

    def _drop(self, why):
        self.connected = False
        self.outbox.take()                          # stale values must not arrive after a reconnect
        try:
            self.serial.close()
        except OSError:
            pass
        self._set_status(why)

    def _feed(self, data):
        """Split the byte stream into BND1 frames and text lines."""
        buf = self._buffer
        buf += data
        while buf:
            magic = buf.find(MAGIC)
            newline = buf.find(b"\n")
            if magic == 0:
                if len(buf) < 6:
                    return
                n = buf[4]
                if len(buf) < 6 + 2 * n:
                    return
                self._band_frame(bytes(buf[4:6 + 2 * n]))
                del buf[:6 + 2 * n]
            elif newline >= 0 and (magic < 0 or newline < magic):
                self._text(buf[:newline].decode(errors="replace").strip())
                del buf[:newline + 1]
            elif magic > 0:
                del buf[:magic]                     # a fragment with no line end: not ours
            else:
                if len(buf) > MAX_TEXT:
                    buf.clear()
                return

    def _band_frame(self, payload):
        n, ref = payload[0], payload[1]
        data = np.frombuffer(payload, np.uint8, 2 * n, 2).astype(np.float32) / 255.0
        ref = float(ref - 256 if ref > 127 else ref)
        self.frames.append((data[:n], data[n:], ref, sources.AUDIO_DT))
        if self.recording is not None:
            self.recording.append((time.perf_counter(), data[:n].copy(), data[n:].copy(), ref))

    def _text(self, line):
        if not line:
            return
        if line.startswith("err"):
            self._event("error", line)
            return
        self._sync.feed(line)
        if self._sync.done:
            self.device = self._sync.snapshot()
            self._sync.reset()
            self._event("sync", self.device)


class LinkSource:
    """The Teensy's band stream, read through a CeilingLink (which holds the serial port)."""

    def __init__(self, link):
        self.link = link
        self.name = "Teensy (live, via the ceiling link)"
        link.frames.clear()

    def new_frames(self, t):
        frames = []
        while self.link.frames:
            frames.append(self.link.frames.popleft())
        return frames

    def start_recording(self):
        self.link.recording = []

    def stop_recording(self, path):
        frames, self.link.recording = self.link.recording, None
        return sources.save_recording(path, frames)

    def close(self):
        self.link.recording = None                  # the link itself stays up

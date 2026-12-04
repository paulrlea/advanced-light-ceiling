"""Independent 30 Hz worker. OLA is imported only for explicit live output."""
import array
import copy
import threading
import time
from .engine import Engine


class Runtime:
    def __init__(self, config, backend="preview", adapter_serial=None, settings=None):
        if backend not in ("preview", "ola", "open-dmx"):
            raise ValueError("Unknown DMX backend")
        self.engine = Engine(config)
        self.backend = backend
        self.adapter_serial = adapter_serial
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.connected = backend == "preview"
        if settings is not None:
            self.engine.update(settings)
        # A DMX packet is a contiguous prefix of the universe. Never transmit
        # slots for an unverified scanner or laser, including zero-valued slots.
        self.verification_limit = None
        if backend != "preview":
            blocked = (f for f in self.engine.config["fixtures"]
                       if f["kind"] != "par" and not f["verified"])
            self.verification_limit = min(blocked, key=lambda f: f["address"], default=None)
        self.channel_limit = self.verification_limit["address"] - 1 if self.verification_limit else 512
        self.heartbeat = time.monotonic()
        self.frame = bytes(512)
        self.frames = 0
        self.error = ""
        self.status = "Preview only" if backend == "preview" else "Starting Open DMX" if backend == "open-dmx" else "Starting OLA"
        self.pending_at = None
        self.thread = threading.Thread(target=self._run, name="dmx-output", daemon=True)
        self.thread.start()

    def _active(self, now):
        return self.connected and now - self.heartbeat <= 1 and not self.stop.is_set()

    def _disconnect(self):
        with self.lock:
            self.connected = False
            self.engine.aim(pan=0)

    def feed(self, line):
        with self.lock:
            return self.engine.cue.feed(line, time.monotonic())

    def update(self, values):
        with self.lock:
            self.engine.update(values)

    def aim(self, **values):
        with self.lock:
            self.engine.aim(**values)

    def nudge(self, axis, delta):
        with self.lock:
            self.engine.nudge(axis, delta)

    def snapshot(self):
        with self.lock:
            return dict(settings=copy.deepcopy(self.engine.settings), frame=self.frame,
                        enabled=self.channel_limit > 0 and self._active(time.monotonic()), status=self.status, error=self.error,
                        fresh=self.engine.cue.fresh(time.monotonic()), frames=self.frames,
                        spatial=self.engine.cue.par_rgb is not None,
                        positions=copy.deepcopy(self.engine.positions))

    def beat(self):
        with self.lock:
            self.heartbeat = time.monotonic()

    def _frame(self):
        with self.lock:
            now = time.monotonic()
            self.frame = self.engine.render(now, dark=not self._active(now),
                                            channel_limit=self.channel_limit)
            self.frames += 1
            return self.frame

    def _run(self):
        try:
            if self.backend == "preview":
                while not self.stop.is_set():
                    self._frame()
                    self.stop.wait(1 / self.engine.config["hz"])
                self._frame()
                return
            if self.backend == "open-dmx":
                self._run_open_dmx()
                return
            from ola.ClientWrapper import ClientWrapper
            wrapper = ClientWrapper()
            client = wrapper.Client()
            self.status = "OLA connected"
            self.connected = True
            interval = round(1000 / self.engine.config["hz"])

            closing_frame = False

            def sent(state):
                self.pending_at = None
                if not state.Succeeded():
                    self.error = "OLA rejected DMX output; restart output after checking OLA"
                    self._disconnect()
                if closing_frame:
                    wrapper.Stop()

            def tick():
                nonlocal closing_frame
                if not self.channel_limit:
                    if self.stop.is_set():
                        wrapper.Stop()
                        return
                    self._frame()
                elif self.pending_at is not None:
                    if time.monotonic() - self.pending_at > 0.75:
                        self.error = "OLA acknowledgement timed out; restart output"
                        self._disconnect()
                        wrapper.Stop()
                        return
                else:
                    closing_frame = self.stop.is_set()
                    self.pending_at = time.monotonic()
                    client.SendDmx(self.engine.config["universe"], array.array("B", self._frame()[:self.channel_limit]), sent)
                wrapper.AddEvent(interval, tick)

            wrapper.AddEvent(0, tick)
            wrapper.Run()
            if not self.stop.is_set():
                self.error = self.error or "OLA disconnected; restart output"
        except Exception as exc:
            self.error = f"DMX output failed: {exc}"
        finally:
            self._disconnect()
            if self.backend == "ola":
                self.status = "Output stopped"

    def _run_open_dmx(self):
        from .open_dmx import OpenDmx
        adapter = None
        try:
            while not self.stop.is_set():
                started = time.monotonic()
                if adapter is None:
                    try:
                        adapter = OpenDmx(self.adapter_serial)
                        with self.lock:
                            self.error = ""
                            self.status = "Open DMX connected"
                            self.connected = True
                    except (OSError, ValueError) as exc:
                        with self.lock:
                            self.error = str(exc)
                            self.status = "Waiting for Open DMX adapter"
                        self.stop.wait(1)
                        continue
                try:
                    with self.lock:
                        frame = self._frame()
                        if self.channel_limit:
                            adapter.send(frame[:self.channel_limit])
                except (OSError, ValueError) as exc:
                    self._disconnect()
                    with self.lock:
                        self.error = str(exc)
                        self.status = "Open DMX disconnected"
                    adapter.close()
                    adapter = None
                    self.stop.wait(1)
                self.stop.wait(max(0, 1/self.engine.config["hz"] - (time.monotonic()-started)))
        finally:
            if adapter is not None:
                try:
                    self._disconnect()
                    if self.channel_limit:
                        adapter.send(self._frame()[:self.channel_limit])
                finally:
                    adapter.close()

    def close(self):
        self._disconnect()
        self.stop.set()
        self.thread.join(timeout=2)

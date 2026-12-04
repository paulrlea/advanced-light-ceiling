"""Remote control socket for the simulator.

Lets the control panel (Control/panel) drive the simulator with the same commands it will send
to the Teensy, so the mapping can be tested before the LED firmware exists. Plain text, one
command per line:

    effect <index|name>        select an effect
    set fx.<param> <value>     set a parameter of the current effect
    set brightness <value>     master brightness, 0-1
    set strobe <0|1>           manual strobe overlay on/off (panel pad A5)
    set strobe_bpm <40-1000>   strobe rate, clamped for safety by lc::Show (panel knob K1)
    set palette <0-24>         global palette (the panel's keys); recolours what is running
    set color_mode <0-3>       on effect change: 0 effect defaults, 1 hold, 2 random, 3 cycle
    set color_cycle_s <5-600>  cycle mode: seconds per palette
    trigger <1|0> [velocity]   the selected effect's manual trigger (panel pad B8): press, release
    set <name> <value>         Visualizer tuning: range, gamma, attack, release, norm, normtime.
                               Only --source pc runs that DSP; with any other source the value is
                               stored and applied if PC audio is selected later
    list                       describe everything, ending with "# end"
    hello                      one line: device, protocol, catalog fingerprint, session, uptime
    state                      live values only, ending with "# end"
    ping                       "ok"
    dmx                        versioned fixture cue snapshot (Control/dmx/README.md)
    dmxpreview <JSON>           simulator-only patch + 512-byte frame for the fixture map
    dmxpreview                 inspect the map's source and current frame as hex
    save                       refused: the Teensy owns saved state

The `list` reply, one item per line (fields after the numbers are separated by " | "):

    # effect <index> <name> | <description> | trigger <label, empty if none> | palette <signature, -1 if none>
    # palette <index> <name> | <16 colours as #rrggbb, sRGB>
    # selected <index> <name>
    # param <setting> <min> <max> <default> <step> <value> | <unit> | <description>
    # source <audio source name>
    # sound live | # sound stored (...)
    # end

`<setting>` is exactly the name `set` takes: `fx.<param>`, `brightness`, `strobe`, `strobe_bpm`,
or a Visualizer tuning name. It carries what Control/effect_catalog.json holds, so the panel can
build its pages from a running ceiling instead of a generated file.

`hello` and `state` exist so a panel can mirror a running ceiling instead of pushing stale values
over it (PANEL_PLAN -> Who owns what):

    # device <name> | proto <n> | catalog <8 hex> | session <8 hex> | uptime <s> | effects <n> | leds <n> | source <name>

    # selected <index> <name>
    # value <setting> <value>
    # active_palette <index> <name>      what the effect is drawing with (may be its own palette)
    # saved 0 | 1 | unsupported
    # end

`catalog` is lc::catalogHash(): every effect and parameter name, range, default and step. If it
differs from the panel's Control/effect_catalog.json, that catalog is stale and its pads and knobs
point at the wrong things. `session` changes on every device restart: same session after a
reconnect means the panel's mirror is still valid, a new one means the device restarted and the
panel must re-read `state`.

`effect` also reports the global palette afterwards, because random colour mode picks a new one on
every effect change:

    ok effect <index> <name>
    # report palette <index>

A `# report <setting> <value>` line is a value the device changed by itself; a mirroring panel
applies it without sending anything back.

Replies start with "ok" or "err". The socket thread hands commands to the Qt thread through a
queue, because the engine isn't thread-safe; the caller waits for the reply.

No authentication: bind to localhost unless the panel is on another machine, and only on a
network you trust.
"""

import queue
import socket
import threading

TIMEOUT_S = 2.0


class _Request:
    __slots__ = ("line", "reply", "done")

    def __init__(self, line):
        self.line = line
        self.reply = "err timeout"
        self.done = threading.Event()


class ControlServer:
    """Accepts connections on its own thread and queues commands for the Qt thread."""

    def __init__(self, host="127.0.0.1", port=5051):
        self.host = host
        self.port = port
        self.queue = queue.Queue()
        self.clients = 0
        self.last_error = None
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((host, port))
        self._sock.listen(4)
        self._sock.settimeout(0.5)
        threading.Thread(target=self._accept, daemon=True, name="control-accept").start()

    def _accept(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.clients += 1
            threading.Thread(target=self._serve, args=(conn,), daemon=True,
                             name="control-client").start()

    def _serve(self, conn):
        buffer = b""
        with conn:
            conn.settimeout(0.5)
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    raw, _, buffer = buffer.partition(b"\n")
                    line = raw.decode(errors="replace").strip()
                    if not line:
                        continue
                    request = _Request(line)
                    self.queue.put(request)
                    request.done.wait(TIMEOUT_S)
                    try:
                        conn.sendall((request.reply + "\n").encode())
                    except OSError:
                        return
        self.clients -= 1

    def drain(self, handler):
        """Called from the Qt thread: applies queued commands with `handler(line) -> reply`."""
        while True:
            try:
                request = self.queue.get_nowait()
            except queue.Empty:
                return
            try:
                request.reply = handler(request.line) or "ok"
            except Exception as e:                       # a bad command must not kill the render loop
                request.reply = f"err {type(e).__name__}: {e}"
                self.last_error = request.reply
            request.done.set()

    def close(self):
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass

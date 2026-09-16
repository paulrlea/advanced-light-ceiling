"""Remote control socket for the simulator.

Lets the control panel (Control/panel) drive the simulator with the same commands it will send
to the Teensy, so the mapping can be tested before the LED firmware exists. Plain text, one
command per line:

    effect <index|name>        select an effect
    set fx.<param> <value>     set a parameter of the current effect
    set brightness <value>     master brightness, 0-1
    set <name> <value>         Visualizer tuning (only with --source pc, which runs the same DSP)
    list                       describe effects and parameters, ending with "# end"
    ping                       "ok"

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

"""Band-level sources for the simulator: synthetic music, silence, the live Teensy, PC audio, or a recording.

Audio runs on its own clock, like on the ceiling. `new_frames(t)` returns every analysis frame
produced since the previous call, as (left, right, agc_ref_db, dt_s) with 32 float32 bands in
0-1 (the values the Visualizer sketch sends in its BND1 frames); the simulator pushes each one
into lc::Show and renders LED frames at their own rate. `frame(t)` on the time-based sources
returns the frame at time t, for tools that render lock-step.
"""

import collections
import pathlib
import sys
import threading
import time

import numpy as np
import serial

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from spectrum import find_port, open_quiet, read_exact  # noqa: E402

NUM_BANDS = 32
AUDIO_DT = 512 / (24_000_000 / 544)  # Visualizer HOP / sample rate: 11.6 ms, 86.2 frames/s
MAX_BACKLOG = 8  # after a stall (window drag, DLL build), keep only the latest frames


def save_recording(path, frames):
    """Writes [(perf_counter time, left, right, ref)] as a .npz RecordingSource replays; returns the count."""
    if not frames:
        return 0
    t0 = frames[0][0]
    np.savez_compressed(path, t=np.array([f[0] - t0 for f in frames]),
                        left=np.array([f[1] for f in frames]), right=np.array([f[2] for f in frames]),
                        ref=np.array([f[3] for f in frames], np.float32))
    return len(frames)


class _ClockedSource:
    """A source defined as a function of time, sampled on the Visualizer's audio frame grid."""

    _next = None

    def new_frames(self, t):
        k_now = int(t // AUDIO_DT)
        if self._next is None or k_now - self._next >= MAX_BACKLOG:
            self._next = max(k_now - MAX_BACKLOG + 1, 0) if self._next is not None else k_now
        frames = [(*self.frame(k * AUDIO_DT), AUDIO_DT) for k in range(self._next, k_now + 1)]
        self._next = k_now + 1
        return frames


class _QueuedSource:
    """A source whose frames arrive on another thread; they queue here until the simulator asks."""

    def _init_queue(self):
        self._queue = collections.deque(maxlen=MAX_BACKLOG)

    def new_frames(self, t):
        frames = []
        while self._queue:
            frames.append(self._queue.popleft())
        return frames


class SyntheticSource(_ClockedSource):
    """A 120 BPM groove: kick on every beat, snare on 2 and 4, eighth-note hats panning L/R, slow pad."""

    name = "Synthetic demo"

    def __init__(self):
        self._rng = np.random.default_rng(7)
        self._pos = np.arange(NUM_BANDS) / (NUM_BANDS - 1)

    def frame(self, t):
        beat = 0.5
        phase = t % beat
        beat_index = int(t // beat) % 4
        kick = np.exp(-phase * 9)
        snare = np.exp(-phase * 12) if beat_index in (1, 3) else 0.0
        eighth = int(t // 0.25)
        hat = np.exp(-(t % 0.25) * 30)
        pad = 0.35 + 0.15 * np.sin(2 * np.pi * t / 7)
        x = self._pos
        base = 0.35 * pad * np.exp(-((x - 0.45) / 0.3) ** 2)
        # A kick the way the Teensy sees a real one (calibration/results/tech_house_baseline/
        # signatures.png): a short click across the low mids, then a pitch sweep from about
        # band 8 (200 Hz) down into the bottom bands over 100 ms, ringing on down there.
        sweep = 0.25 * np.exp(-phase / 0.05)
        kick_shape = np.exp(-((x - sweep) / 0.08) ** 2) + 0.6 * np.exp(-x / 0.1)
        click = 0.5 * np.exp(-phase / 0.012) * np.exp(-((x - 0.3) / 0.25) ** 2)
        body = base + 0.9 * kick * kick_shape + click + 0.6 * snare * np.exp(-((x - 0.5) / 0.15) ** 2)
        hats = 0.55 * hat * np.clip((x - 0.65) / 0.35, 0, 1)
        left = body + hats * (1.0 if eighth % 2 else 0.35)
        right = body + hats * (0.35 if eighth % 2 else 1.0)
        noise = self._rng.normal(0, 0.03, (2, NUM_BANDS))
        return (np.clip(left + noise[0], 0, 1).astype(np.float32),
                np.clip(right + noise[1], 0, 1).astype(np.float32), -20.0)

    def close(self):
        pass


class SilenceSource(_ClockedSource):
    """All bands at zero: what the Teensy and PC sources send when nothing is playing."""

    name = "Silence"

    def frame(self, t):
        zeros = np.zeros(NUM_BANDS, np.float32)
        return zeros, zeros, -40.0

    def close(self):
        pass


class TeensySource(_QueuedSource):
    """Live BND1 frames from the Visualizer sketch; optionally records them."""

    name = "Teensy (live)"

    def __init__(self, port=None):
        self._serial = open_quiet(port or find_port())
        self._serial.write(b"b")
        self._latest = (np.zeros(NUM_BANDS, np.float32), np.zeros(NUM_BANDS, np.float32), -40.0)
        self._init_queue()
        self._recording = None
        self._stop = threading.Event()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        tail = b""
        while not self._stop.is_set():
            try:
                b = self._serial.read(1)
                if not b:
                    continue
                tail = (tail + b)[-4:]
                if tail != b"BND1":
                    continue
                n, ref = read_exact(self._serial, 2)
                data = np.frombuffer(read_exact(self._serial, 2 * n), np.uint8).astype(np.float32) / 255.0
                ref = float(ref - 256 if ref > 127 else ref)
                self._latest = (data[:n], data[n:], ref)
                self._queue.append((*self._latest, AUDIO_DT))
                if self._recording is not None:
                    self._recording.append((time.perf_counter(), data[:n].copy(), data[n:].copy(), ref))
            except (TimeoutError, serial.SerialException):
                pass

    def frame(self, t):
        return self._latest

    def start_recording(self):
        self._recording = []

    def stop_recording(self, path):
        frames, self._recording = self._recording, None
        return save_recording(path, frames)

    def close(self):
        self._stop.set()
        try:
            self._serial.write(b"a")
            self._serial.close()
        except serial.SerialException:
            pass


class PcAudioSource(_QueuedSource):
    """The PC's own audio output (WASAPI loopback of the default output device), run through
    dsp.BandProcessor: a reference for what the Teensy should see, not ground truth."""

    def __init__(self):
        import pyaudiowpatch as pyaudio  # imported here so the simulator runs without it
        from dsp import BandProcessor

        self._pyaudio = pyaudio
        self._pa = pyaudio.PyAudio()
        try:
            device = self._find_loopback()
            self.device_name = device["name"]
            rate = int(device["defaultSampleRate"])
            self.channels = int(device["maxInputChannels"])
            self.processor = BandProcessor(rate)
            self.name = f"PC audio: {self.device_name}"
            self._lock = threading.Lock()
            self._buffer = np.zeros((2, self.processor.n), np.float32)
            self._pending = np.zeros((2, 0), np.float32)
            self._latest = (np.zeros(NUM_BANDS, np.float32), np.zeros(NUM_BANDS, np.float32), -40.0)
            self._init_queue()
            self._last_audio = time.perf_counter()
            self._stream = self._pa.open(format=pyaudio.paFloat32, channels=self.channels, rate=rate, input=True,
                                         input_device_index=device["index"], frames_per_buffer=self.processor.hop,
                                         stream_callback=self._callback)
        except Exception:
            self._pa.terminate()
            raise

    def _find_loopback(self):
        pa = self._pa
        wasapi = pa.get_host_api_info_by_type(self._pyaudio.paWASAPI)
        speakers = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if speakers.get("isLoopbackDevice"):
            return speakers
        for device in pa.get_loopback_device_info_generator():
            if speakers["name"] in device["name"]:
                return device
        raise RuntimeError(f"no loopback capture device for '{speakers['name']}'")

    def _callback(self, in_data, frame_count, time_info, status):
        samples = np.frombuffer(in_data, np.float32).reshape(-1, self.channels)
        stereo = samples[:, :2].T if self.channels >= 2 else np.vstack([samples[:, 0]] * 2)
        with self._lock:
            self._consume(stereo)
            self._last_audio = time.perf_counter()
        return None, self._pyaudio.paContinue

    def _consume(self, stereo):
        hop = self.processor.hop
        self._pending = np.concatenate([self._pending, stereo], axis=1)
        while self._pending.shape[1] >= hop:
            self._buffer = np.concatenate([self._buffer[:, hop:], self._pending[:, :hop]], axis=1)
            self._pending = self._pending[:, hop:]
            bands, ref = self.processor.process(self._buffer)
            self._latest = (bands[0].copy(), bands[1].copy(), float(ref))
            self._queue.append((*self._latest, self.processor.dt))

    def new_frames(self, t):
        # WASAPI loopback delivers nothing while no app is playing; feed silence so bars decay.
        with self._lock:
            idle = time.perf_counter() - self._last_audio
            if idle > 3 * self.processor.dt:
                hops = min(int(idle / self.processor.dt), 20)
                self._consume(np.zeros((2, hops * self.processor.hop), np.float32))
                self._last_audio = time.perf_counter()
            return super().new_frames(t)

    def close(self):
        try:
            self._stream.stop_stream()
            self._stream.close()
        finally:
            self._pa.terminate()


class RecordingSource(_ClockedSource):
    """Replays a recording saved by TeensySource, looping."""

    def __init__(self, path):
        data = np.load(path)
        self.name = f"Recording: {pathlib.Path(path).name}"
        self._t, self._left, self._right, self._ref = data["t"], data["left"], data["right"], data["ref"]
        self._duration = float(self._t[-1]) if len(self._t) > 1 else 1.0

    def frame(self, t):
        k = int(np.searchsorted(self._t, t % self._duration, side="right")) - 1
        k = max(k, 0)
        return self._left[k], self._right[k], float(self._ref[k])

    def close(self):
        pass

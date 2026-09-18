"""numpy port of the Visualizer sketch's band processing (Visualizer/Visualizer.ino).

Used to turn the PC's own audio into the same 32 band levels the Teensy streams, as a
reference while designing effects. It mirrors processFrame(), updateNormalization() and
the band layout; keep it in sync when the firmware's chain changes.

Differences from the Teensy (by design, so treat results as a reference, not ground truth):
- the input is the digital stream, so there is no analog front end, ADC noise or clipping;
- levels are relative to digital full scale instead of the ADC's 12-bit range;
- the window is resized for the stream's sample rate (2228 samples at 48 kHz) so the window
  length and bin width, and therefore the band edges, match the Teensy's 2048 samples at 44.1 kHz.
"""

import numpy as np

TEENSY_FS = 24_000_000 / 544
TEENSY_N = 2048
TEENSY_HOP = 512
NUM_BANDS = 32
F_LOW, F_HIGH = 40.0, 16000.0

HEADROOM_DB = 3.0
REF_MIN_DB = -40.0
REF_DECAY_DB_PER_S = 6.0
GATE = 2.0
NORM_MAX_BOOST_DB = 15.0
BELOW_DISPLAY_DB = 6.0
DIGITAL_NOISE_RMS = 3e-5  # about -90 dBFS: stands in for the Teensy's calibrated noise floor

DEFAULT_PARAMS = {"range": 30.0, "attack": 10.0, "release": 120.0, "gamma": 1.5, "norm": 0.0, "normtime": 4.0}
# (min, max, step, description) matching applyParams() limits in the firmware. The steps are what
# one control-panel knob detent moves (Control/panel/gen_catalog.py lists the same ones); `norm`
# is a continuous strength here, not the on/off the panel's catalog assumes.
PARAM_INFO = {
    "range": (6, 80, 1, "dB span from dark to full; smaller = more contrast"),
    "attack": (1, 500, 1, "ms for bars to rise"),
    "release": (12, 2000, 1, "ms for bars to fall"),
    "gamma": (0.25, 6, 0.05, "contrast curve: 1 = linear in dB, higher = peaks pop"),
    "norm": (0, 1, 0.05, "per-band normalization strength: tames constant bass, lifts quiet bands"),
    "normtime": (0.5, 60, 0.5, "seconds of music the normalization averages over"),
}


def teensy_band_edges():
    """Band edges as Teensy FFT bin indices (setupBands() in Visualizer.ino)."""
    edges = []
    for i in range(NUM_BANDS + 1):
        f = F_LOW * (F_HIGH / F_LOW) ** (i / NUM_BANDS)
        b = int(np.floor(f * TEENSY_N / TEENSY_FS + 0.5))  # lround for positive values
        if i > 0 and b <= edges[-1]:
            b = edges[-1] + 1
        edges.append(min(b, TEENSY_N // 2))
    return np.array(edges)


class BandProcessor:
    def __init__(self, sample_rate):
        self.fs = float(sample_rate)
        self.n = int(round(TEENSY_N * self.fs / TEENSY_FS))
        self.hop = int(round(TEENSY_HOP * self.fs / TEENSY_FS))
        self.dt = self.hop / self.fs
        self.window = np.hanning(self.n).astype(np.float32)  # same as the firmware's 0.5(1 - cos(2 pi i/(N-1)))

        teensy_bin_hz = TEENSY_FS / TEENSY_N
        edges = np.round(teensy_band_edges() * teensy_bin_hz / (self.fs / self.n)).astype(int)
        self.edges = np.minimum(edges, self.n // 2)
        self.band_edges_hz = self.edges * self.fs / self.n
        widths = np.diff(self.edges)
        # Power normalized so a full-scale sine (amplitude 1.0) summed over its band = 1 (0 dB).
        self.power_scale = 1.0 / (0.09375 * self.n * self.n)
        per_bin = 4.0 * DIGITAL_NOISE_RMS ** 2 / self.n
        self.floor_p = np.tile(per_bin * widths, (2, 1))

        self.params = dict(DEFAULT_PARAMS)
        self._apply_params()
        self.level_db = np.full((2, NUM_BANDS), REF_MIN_DB - 80.0)
        self.band_avg_p = np.zeros(NUM_BANDS)
        self.ref_db = REF_MIN_DB
        self.silence_decay = 10 ** (-20.0 * self.dt / 10.0)
        self.output = np.zeros((2, NUM_BANDS), np.float32)

    def set_param(self, name, value):
        lo, hi, _, _ = PARAM_INFO[name]
        self.params[name] = float(np.clip(value, lo, hi))
        if name == "norm":
            self.ref_db = REF_MIN_DB - 80.0  # re-acquire the AGC level, as the firmware does
        self._apply_params()
        return self.params[name]

    def _apply_params(self):
        p = self.params
        self.attack_a = 1.0 - np.exp(-self.dt * 1000.0 / p["attack"])
        self.release_a = 1.0 - np.exp(-self.dt * 1000.0 / p["release"])
        self.norm_a = 1.0 - np.exp(-self.dt / p["normtime"])

    def band_power(self, frame):
        """frame: (2, n) float samples -> (2, NUM_BANDS) normalized band power."""
        x = frame - frame.mean(axis=1, keepdims=True)
        spectrum = np.abs(np.fft.rfft(x * self.window, axis=1)[:, : self.n // 2]) ** 2
        cumulative = np.concatenate([np.zeros((2, 1)), np.cumsum(spectrum, axis=1)], axis=1)
        return (cumulative[:, self.edges[1:]] - cumulative[:, self.edges[:-1]]) * self.power_scale

    def process(self, frame):
        """One hop: frame (2, n) float samples -> (2, NUM_BANDS) float32 levels 0-1, AGC ref dB."""
        return self.process_power(self.band_power(frame))

    def process_power(self, power):
        """The same from band_power()'s result, for callers that compute the FFTs in bulk."""
        p = self.params
        gated = np.maximum(power - GATE * self.floor_p, 0.0)

        # updateNormalization()
        silent = gated.sum() < GATE * self.floor_p.sum()
        if silent:
            self.band_avg_p *= self.silence_decay
        else:
            self.band_avg_p += (0.5 * (gated[0] + gated[1]) - self.band_avg_p) * self.norm_a
        gate_p = 0.5 * GATE * (self.floor_p[0] + self.floor_p[1])
        has_content = self.band_avg_p > gate_p
        avg_db = 10.0 * np.log10(np.maximum(self.band_avg_p, gate_p))
        offsets = p["norm"] * np.minimum(avg_db.mean() - avg_db, NORM_MAX_BOOST_DB)
        shift = offsets[np.argmax(np.where(has_content, avg_db, -np.inf))] if has_content.any() else 0.0

        # processFrame()
        floor_db = self.ref_db + HEADROOM_DB - p["range"] - BELOW_DISPLAY_DB
        with np.errstate(divide="ignore"):
            db = np.where(gated > 0, 10.0 * np.log10(gated) + offsets, floor_db)
        db = np.maximum(db, floor_db)
        level = np.maximum(self.level_db, floor_db)
        level += (db - level) * np.where(db > level, self.attack_a, self.release_a)
        self.level_db = level
        frame_max = max(floor_db, float(level.max()))
        self.ref_db = max(frame_max, self.ref_db - REF_DECAY_DB_PER_S * self.dt)
        self.ref_db = max(self.ref_db, REF_MIN_DB + min(shift, 0.0))

        bottom = self.ref_db + HEADROOM_DB - p["range"]
        v = np.clip((level - bottom) / p["range"], 0.0, 1.0)
        if p["gamma"] != 1.0:
            v = v ** p["gamma"]
        # The firmware sends round(v * 255) / 255; match that quantization.
        self.output = (np.floor(v * 255.0 + 0.5) / 255.0).astype(np.float32)
        return self.output, self.ref_db

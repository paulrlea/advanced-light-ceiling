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

# Vocal estimate (measureVocal() in the firmware): centre-panned, sustained sound below 8 kHz.
VOCAL_MAX_HZ = 8000.0
VOCAL_TIME_FRAMES = 5    # sustained = the median of this many frames (odd), the current one included
VOCAL_FREQ_BINS = 17     # a drum hit = the median of this many neighbouring bins (odd)
CENTRE_SHARPNESS = 0.0   # how strictly L and R must match to count as centre-panned; 0 = no centre test
# (off: on the DJ library the centre test lost vocal and separated nothing, calibration/results/vocals.md)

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
        self.offsets = np.zeros(NUM_BANDS)

        # Vocal estimate (see process()): bins below VOCAL_MAX_HZ, a short history of their
        # centre-panned power, and the vocal bands' own smoothed levels.
        self.vocal_bins = min(int(np.floor(VOCAL_MAX_HZ * TEENSY_N / TEENSY_FS + 0.5)), self.n // 2)
        self.vocal_edges = np.minimum(self.edges, self.vocal_bins)
        self.vocal_history = np.zeros((VOCAL_TIME_FRAMES, self.vocal_bins))
        self.vocal_pos = 0
        self.vocal_level_db = np.full(NUM_BANDS, REF_MIN_DB - 80.0)
        self.vocal = np.zeros(NUM_BANDS, np.float32)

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
        """frame: (2, n) float samples -> (2, NUM_BANDS) normalized band power.

        PipeWire/driver glitches should never be allowed to inject NaNs/Infs into
        the analyzer: one bad sample would otherwise poison the normalization state
        and every feature derived from it.
        """
        frame = np.nan_to_num(np.asarray(frame, dtype=np.float32), nan=0.0, posinf=1.0, neginf=-1.0)
        x = frame - frame.mean(axis=1, keepdims=True)
        spectrum = np.abs(np.fft.rfft(x * self.window, axis=1)[:, : self.n // 2]) ** 2
        cumulative = np.concatenate([np.zeros((2, 1)), np.cumsum(spectrum, axis=1)], axis=1)
        power = (cumulative[:, self.edges[1:]] - cumulative[:, self.edges[:-1]]) * self.power_scale
        return np.nan_to_num(power, nan=0.0, posinf=0.0, neginf=0.0)

    def process(self, frame):
        """One hop: frame (2, n) float samples -> (2, NUM_BANDS) float32 levels 0-1, AGC ref dB.
        Also updates self.vocal: the vocal estimate's 32 levels, 0-1 on the same scale."""
        frame = np.nan_to_num(np.asarray(frame, dtype=np.float32), nan=0.0, posinf=1.0, neginf=-1.0)
        x = frame - frame.mean(axis=1, keepdims=True)
        spec = np.fft.rfft(x * self.window, axis=1)[:, : self.n // 2]
        bin_power = np.abs(spec) ** 2
        cumulative = np.concatenate([np.zeros((2, 1)), np.cumsum(bin_power, axis=1)], axis=1)
        power = (cumulative[:, self.edges[1:]] - cumulative[:, self.edges[:-1]]) * self.power_scale
        vocal_power = self.vocal_power(spec)
        self.vocal_power_raw = vocal_power  # for scoring (sim/vocal_score.py)
        result = self.process_power(power)
        self.process_vocal(vocal_power)
        return result

    def vocal_power(self, spec):
        """measureVocal(): per-band power of what is both centre-panned and sustained.

        1. Centre: a bin whose L and R match in level and phase scores 1 (2 Re(L R*) / (|L|^2+|R|^2)),
           one side only or out of phase scores 0; the bin's power is weighted by that score ^
           CENTRE_SHARPNESS. Lead vocals sit dead centre; most of the backing is spread wider.
        2. Sustained vs hits (harmonic/percussive separation): a note is steady over time in its
           bin, a drum hit is spread across neighbouring bins in one frame. The median over the
           last VOCAL_TIME_FRAMES frames estimates the first, the median over VOCAL_FREQ_BINS
           neighbouring bins the second; the bin keeps h / (h + p) of its centre power. This drops
           the kick and snare, which are centre-panned too.
        """
        k = self.vocal_bins
        left, right = spec[0, :k], spec[1, :k]
        p_sum = np.abs(left) ** 2 + np.abs(right) ** 2
        cross = left.real * right.real + left.imag * right.imag
        with np.errstate(divide="ignore", invalid="ignore"):
            score = np.where(p_sum > 0, 2.0 * cross / p_sum, 0.0)
        score = np.maximum(score, 0.0) ** CENTRE_SHARPNESS
        centre = score * 0.5 * p_sum

        self.vocal_history[self.vocal_pos] = centre
        self.vocal_pos = (self.vocal_pos + 1) % VOCAL_TIME_FRAMES
        sustained = np.median(self.vocal_history, axis=0)
        half = VOCAL_FREQ_BINS // 2
        padded = np.pad(centre, half, mode="edge")
        hits = np.median(np.lib.stride_tricks.sliding_window_view(padded, VOCAL_FREQ_BINS), axis=1)
        total = sustained + hits
        with np.errstate(divide="ignore", invalid="ignore"):
            mask = np.where(total > 0, sustained / total, 0.0)
        vocal = mask * centre

        cumulative = np.concatenate([[0.0], np.cumsum(vocal)])
        return (cumulative[self.vocal_edges[1:]] - cumulative[self.vocal_edges[:-1]]) * self.power_scale

    def process_vocal(self, vocal_power):
        """processVocal(): the vocal bands through the same gate, normalization offsets, smoothing
        and display scale as the mix (after process_power), so a vocal level never reads above the
        mix it came from."""
        p = self.params
        gated = np.maximum(vocal_power - GATE * 0.5 * (self.floor_p[0] + self.floor_p[1]), 0.0)
        floor_db = self.ref_db + HEADROOM_DB - p["range"] - BELOW_DISPLAY_DB
        with np.errstate(divide="ignore"):
            db = np.where(gated > 0, 10.0 * np.log10(gated) + self.offsets, floor_db)
        db = np.maximum(db, floor_db)
        level = np.maximum(self.vocal_level_db, floor_db)
        level += (db - level) * np.where(db > level, self.attack_a, self.release_a)
        self.vocal_level_db = level
        bottom = self.ref_db + HEADROOM_DB - p["range"]
        v = np.clip((level - bottom) / p["range"], 0.0, 1.0)
        if p["gamma"] != 1.0:
            v = v ** p["gamma"]
        self.vocal = (np.floor(v * 255.0 + 0.5) / 255.0).astype(np.float32)
        return self.vocal

    def process_power(self, power):
        """The same from band_power()'s result, for callers that compute the FFTs in bulk."""
        p = self.params
        power = np.nan_to_num(np.asarray(power, dtype=np.float32), nan=0.0, posinf=0.0, neginf=0.0)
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
        self.offsets = offsets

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
        self.output = np.nan_to_num(self.output, nan=0.0, posinf=1.0, neginf=0.0)
        self.ref_db = float(np.nan_to_num(self.ref_db, nan=REF_MIN_DB, posinf=0.0, neginf=REF_MIN_DB))
        return self.output, self.ref_db

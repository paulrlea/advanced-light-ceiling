"""Calibrate the audio analyzer and the effects against real music.

The synthetic source is a toy; this measures what the shared analyzer and every effect actually do
on segments of real tracks, so detection constants and effect responses can be tuned with numbers.

    python sim/calibrate.py suggest techno "D:/Music/a.mp3" "D:/Music/b.flac" --add   # propose segments
    python sim/calibrate.py chunk calibration/audio/set.flac --genre hard_dance        # a recorded set
    python sim/calibrate.py import                  # calibration/segments.json -> calibration/bands/*.npz
    python sim/calibrate.py report                  # analyzer + effect metrics, all segments
    python sim/calibrate.py report --genre techno --effects "Pulse,Beat tiles" --save baseline
    python sim/calibrate.py report --compare baseline --analyzer bass_hit_rise=0.06
    python sim/calibrate.py sweep --genre house     # grid over the analyzer's kick settings
    python sim/calibrate.py selftest                # a generated track with known kicks: checks this tool

How it works (see calibration/README.md for choosing segments):
- `import` decodes each segment (plus up to 8 s before it, so the auto-gain settles) and runs it
  through sim/dsp.py, the numpy port of the Visualizer chain, into the 32 band levels the Teensy
  would send at 86 frames/s. It also analyses the raw audio at full resolution for reference labels:
  kick times (low-band spectral flux) and a beat grid (the segment's BPM from the manifest, or an
  estimate). Only band levels and labels are stored, never audio.
- `report` plays the bands through the real effect library (the simulator's DLL) and measures:
  - analyzer: bass hits against the reference kicks (precision, recall, latency), onset rate and
    how many onsets fall off the 8th-note grid, and the spread of level/bass/mid/treble;
  - effects: brightness, contrast, time spent dark or pinned at full, frame-to-frame jitter, how
    well brightness follows the kicks, and how consistent all of that is from track to track.
- `sweep` tries combinations of the analyzer's kick settings and ranks them by kick F1.

The reference labels come from a detector too. `selftest` checks it on a generated track whose kick
times are known, and the report says how many kicks it found per segment so odd ones stand out.
"""

import argparse
import datetime
import itertools
import json
import pathlib
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))

import dsp  # noqa: E402
import layout as layouts  # noqa: E402
import native  # noqa: E402

CAL = ROOT / "calibration"
MANIFEST = CAL / "segments.json"
BANDS = CAL / "bands"
RESULTS = CAL / "results"
AUDIO_FPS = dsp.TEENSY_FS / dsp.TEENSY_HOP  # 86.2
PREROLL_S = 8.0
MATCH_EARLY_S = 0.03   # a bass hit may be credited to a kick up to this long before it ...
MATCH_LATE_S = 0.20    # ... or this long after (the chain has a 46 ms window plus smoothing)
GRID_TOLERANCE_S = 0.07
LOCK_WIDTH_S = 0.07    # bass hits within this slice of the beat count as locked to it
ACTIVE_BEAT = 0.25     # a beat whose low end rises by this much of the segment's loud low end has a kick


# ------------------------------------------------------------------------------------------ utils
def parse_time(value):
    """Seconds from 90, 90.5, "1:30" or "1:30.5"."""
    if isinstance(value, (int, float)):
        return float(value)
    parts = str(value).strip().split(":")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    return seconds


def load_manifest():
    if not MANIFEST.exists():
        sys.exit(f"no manifest at {MANIFEST.relative_to(ROOT)}; copy segments.example.json and fill it in")
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return data.get("audio_dir", ""), data.get("segments", [])


def read_audio(path, start_s, stop_s):
    """(samples (2, n) float32, sample rate) for [start_s, stop_s) of a file."""
    import soundfile as sf  # pip install soundfile (WAV, AIFF, FLAC, MP3, OGG)
    info = sf.info(str(path))
    fs = info.samplerate
    frames = int(round((stop_s - start_s) * fs))
    x, _ = sf.read(str(path), start=int(round(start_s * fs)), frames=frames, dtype="float32", always_2d=True)
    x = x.T
    if x.shape[0] == 1:
        x = np.vstack([x, x])
    return x[:2], fs


def stft_power(mono, fs, n_fft, hop):
    count = 1 + (len(mono) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(count)[:, None]
    frames = mono[idx] * np.hanning(n_fft).astype(np.float32)
    return np.abs(np.fft.rfft(frames, axis=1)) ** 2, np.fft.rfftfreq(n_fft, 1.0 / fs)


def moving(x, width, fn):
    """fn (np.mean / np.std) over a centred window of `width` samples."""
    pad = width // 2
    padded = np.pad(x, pad, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, width)[: len(x)]
    return fn(windows, axis=1)


# ---------------------------------------------------------------------------- reference labels
def reference_labels(stereo, fs, bpm=None):
    """Kick times, an onset-strength envelope and a beat grid from the raw audio (times in s from
    the first sample). Kicks: peaks of low-band (30-150 Hz) spectral flux above a local threshold."""
    mono = stereo.mean(axis=0)
    n_fft = 1024 if fs <= 50000 else 2048
    hop = n_fft // 4
    power, freqs = stft_power(mono, fs, n_fft, hop)
    rate = fs / hop
    times = (np.arange(power.shape[0]) * hop + n_fft / 2) / fs

    # Amplitude, not log power: in log terms a side-chained bass line swelling back in after the
    # kick jumps as far as the kick itself, but its amplitude rises slowly and by far less.
    low = power[:, (freqs >= 30) & (freqs <= 150)].sum(axis=1)
    low_amp = np.sqrt(low / (np.percentile(low, 99) + 1e-12))
    low_flux = np.maximum(low_amp - np.concatenate([low_amp[:2], low_amp[:-2]]), 0)  # rise over ~12 ms

    full = np.log1p(100.0 * power / (np.percentile(power, 99) + 1e-12))
    full_flux = np.maximum(np.diff(full, axis=0, prepend=full[:1]), 0).mean(axis=1)

    # A kick is a big jump compared with everything else nearby: side-chained bass swelling back in,
    # claps and toms also move the low band, but by much less than the kick that ducks them.
    width = int(rate * 1.0) | 1
    threshold = np.maximum(0.4 * moving(low_flux, width, np.max),
                           moving(low_flux, width, np.mean) + 2.0 * moving(low_flux, width, np.std))
    threshold = np.maximum(threshold, 0.2 * low_flux.max())
    # ... and the hit itself is about as loud as the loudest low end around it. That rules out the
    # wobble of a kick's tail beating against the bass note, which rises quickly but not far.
    ahead = max(1, int(0.03 * rate))
    body = np.array([low_amp[k:k + ahead + 1].max() for k in range(len(low_amp))])
    loudest = moving(low_amp, width, np.max)
    reach = max(1, int(0.05 * rate))
    peaks = []
    last = -1e9
    for k in range(1, len(low_flux) - 1):
        if low_flux[k] <= threshold[k] or body[k] < 0.7 * loudest[k] or body[k] < 0.3:
            continue
        lo, hi = max(0, k - reach), min(len(low_flux), k + reach + 1)
        if low_flux[k] < low_flux[lo:hi].max():
            continue
        t = times[k] - n_fft / (2 * fs)  # the flux jump lands when the hit enters the window
        if t - last < 0.15:
            continue
        peaks.append(t)
        last = t
    kicks = np.array(peaks)

    envelope = low_flux / (low_flux.max() + 1e-9) + full_flux / (full_flux.max() + 1e-9)
    offset = n_fft / (2 * fs)
    bpm_est = refine_bpm(envelope, rate, times, estimate_bpm(envelope, rate), offset)
    # The grid follows the kicks where there are enough of them: in hard dance the full-band flux is
    # full of off-beat bass and hats, which pull an envelope-based grid off the beat.
    fitted = kick_grid(kicks, times[-1], float(bpm) if bpm else bpm_est, fixed_bpm=bool(bpm))
    if fitted is not None:
        bpm_est = bpm_est if bpm else fitted[0]
        use_bpm, beats = fitted
    else:
        use_bpm = float(bpm) if bpm else bpm_est
        beats = beat_grid(envelope, rate, times, use_bpm, offset)
    # How hard the low end hits on each beat: its rise from just before the beat to the peak just
    # after, relative to the segment's typical low end. Low values are breakdowns (no kick).
    period = 60.0 / use_bpm
    loud = np.percentile(low_amp, 95) + 1e-9
    beat_low = []
    for b in beats:
        before = low_amp[(times >= b - 0.04 - offset) & (times < b - offset)]
        after = low_amp[(times >= b - offset) & (times < b + min(0.1, period / 3) - offset)]
        rise = (after.max() - (before.min() if len(before) else 0.0)) if len(after) else 0.0
        beat_low.append(max(rise, 0.0) / loud)
    return dict(kicks=kicks, beats=beats, bpm=use_bpm, bpm_est=bpm_est, beat_low=np.array(beat_low))


def kick_grid(kicks, duration, bpm, fixed_bpm=False, tolerance=0.035):
    """(bpm, beat times) of the grid that puts the most kicks within `tolerance` of a beat, or None
    when too few kicks line up with any grid (a breakdown)."""
    if len(kicks) < 8:
        return None
    candidates = np.array([bpm]) if fixed_bpm else np.arange(bpm - 2.0, bpm + 2.0, 0.02)
    best = (-1, bpm, 0.0)
    for c in candidates:
        period = 60.0 / c
        phases = np.arange(0.0, period, 0.005)
        rel = (kicks[None, :] - phases[:, None]) % period
        hits = (np.minimum(rel, period - rel) < tolerance).sum(axis=1)
        k = int(np.argmax(hits))
        if hits[k] > best[0] or (hits[k] == best[0] and abs(c - bpm) < abs(best[1] - bpm)):
            best = (int(hits[k]), float(c), float(phases[k]))
    count, c, phase = best
    if count < 0.3 * len(kicks) or count < 8:
        return None
    # Refine the phase to the mean offset of the kicks that lined up.
    period = 60.0 / c
    rel = (kicks - phase + period / 2) % period - period / 2
    phase += float(np.mean(rel[np.abs(rel) < tolerance]))
    return c, np.arange(phase % period, duration, period)


def estimate_bpm(envelope, rate, low=70.0, high=190.0):
    x = envelope - envelope.mean()
    ac = np.correlate(x, x, mode="full")[len(x) - 1:]
    lags = np.arange(len(ac)) / rate
    valid = (lags > 60.0 / high) & (lags < 60.0 / low)
    bpms = 60.0 / lags[valid]
    # Prefer club tempos when an octave is ambiguous (log-normal weight around 130 BPM).
    weight = np.exp(-0.5 * (np.log2(bpms / 130.0) / 0.6) ** 2)
    score = ac[valid] * weight
    k = int(np.argmax(score))
    return float(bpms[k])


def grid_fit(envelope, rate, times, bpm, offset, steps=64):
    """(score, phase) of the best beat grid at `bpm`: the envelope summed at the grid's beats."""
    period = 60.0 / bpm
    phases = period * np.arange(steps) / steps
    beats = np.arange(0.0, times[-1], period)
    idx = np.clip(np.round((phases[:, None] + beats[None, :] + offset) * rate).astype(int), 0, len(envelope) - 1)
    scores = envelope[idx].sum(axis=1) / max(len(beats), 1)
    k = int(np.argmax(scores))
    return float(scores[k]), float(phases[k])


def refine_bpm(envelope, rate, times, bpm, offset):
    """The autocorrelation peak is only as fine as the frame rate; over 30 s that drifts by a beat
    fraction. Pick the tempo near it whose grid lines up best with the envelope."""
    candidates = np.arange(bpm - 1.5, bpm + 1.5, 0.02)
    scores = [grid_fit(envelope, rate, times, c, offset, steps=32)[0] for c in candidates]
    return float(candidates[int(np.argmax(scores))])


def beat_grid(envelope, rate, times, bpm, offset):
    _, phase = grid_fit(envelope, rate, times, bpm, offset)
    return np.arange(phase, times[-1], 60.0 / bpm)


# ---------------------------------------------------------------------------------------- import
def import_segment(seg, audio_dir):
    path = pathlib.Path(seg["file"])
    if not path.is_absolute():
        path = pathlib.Path(audio_dir or CAL / "audio") / path
    if not path.exists():
        raise FileNotFoundError(path)
    start = parse_time(seg.get("start", 0))
    duration = float(seg.get("duration", 30))
    preroll = min(PREROLL_S, start)
    stereo, fs = read_audio(path, start - preroll, start + duration)

    proc = dsp.BandProcessor(fs)
    n, hop = proc.n, proc.hop
    t, left, right, ref = [], [], [], []
    for k in range(0, (stereo.shape[1] - n) // hop + 1):
        bands, ref_db = proc.process(stereo[:, k * hop:k * hop + n])
        t_end = (k * hop + n) / fs - preroll
        if 0.0 <= t_end <= duration:
            t.append(t_end)
            left.append(bands[0].copy())
            right.append(bands[1].copy())
            ref.append(ref_db)

    labels = reference_labels(stereo, fs, seg.get("bpm"))
    in_segment = lambda a: a[(a >= 0) & (a <= duration)]  # noqa: E731
    kicks = in_segment(labels["kicks"] - preroll)
    beat_times = labels["beats"] - preroll
    keep = (beat_times >= 0) & (beat_times <= duration)
    beats = beat_times[keep]
    beat_low = labels["beat_low"][keep]
    drops = np.array([parse_time(d) - start for d in seg.get("drops", [])], float)

    to_u8 = lambda a: np.round(np.array(a) * 255).astype(np.uint8)  # noqa: E731
    meta = dict(id=seg["id"], file=path.name, start=start, duration=duration, genre=seg.get("genre", ""),
                section=seg.get("section", ""), sample_rate=fs, dsp_params=proc.params,
                bpm_manifest=seg.get("bpm"), imported=datetime.datetime.now().isoformat(timespec="seconds"))
    BANDS.mkdir(parents=True, exist_ok=True)
    out = BANDS / f"{seg['id']}.npz"
    np.savez_compressed(out, t=np.array(t, np.float32), left=to_u8(left), right=to_u8(right),
                        ref=np.array(ref, np.float32), kicks=kicks, beats=beats, beat_low=beat_low, drops=drops,
                        bpm=labels["bpm"], bpm_est=labels["bpm_est"], meta=json.dumps(meta))
    return out, len(t), labels, kicks, beats, beat_low


def cmd_import(args):
    audio_dir, segments = load_manifest()
    chosen = [s for s in segments if not args.only or s["id"] in args.only.split(",")]
    if not chosen:
        sys.exit("no segments to import")
    for seg in chosen:
        try:
            out, frames, labels, kicks, beats, beat_low = import_segment(seg, audio_dir)
        except FileNotFoundError as e:
            print(f"{seg['id']:28s} MISSING {e}")
            continue
        bpm_note = ""
        if seg.get("bpm"):
            bpm_note = f" (manifest {seg['bpm']}, estimate {labels['bpm_est']:.1f})"
            if abs(labels["bpm_est"] - float(seg["bpm"])) > 1.5:
                bpm_note += " <- check"
        on, off = split_on_beat(kicks, beats, 60.0 / labels["bpm"])
        active = int(np.sum(beat_low >= ACTIVE_BEAT))
        print(f"{seg['id']:28s} {frames:5d} frames, {labels['bpm']:.1f} BPM{bpm_note}, {len(beats)} beats, "
              f"{active} with a low-end hit; ref kicks {len(on)} on the beat, {len(off)} off it")


# ----------------------------------------------------------------------------------------- report
def load_segments(genre=None, only=None):
    segs = []
    for path in sorted(BANDS.glob("*.npz")):
        d = np.load(path)
        meta = json.loads(str(d["meta"]))
        if genre and meta["genre"] not in genre.split(","):
            continue
        if only and meta["id"] not in only.split(","):
            continue
        if meta["id"].startswith("_selftest") and not (only and meta["id"] in only.split(",")):
            continue
        segs.append(dict(meta=meta, t=d["t"], left=d["left"].astype(np.float32) / 255.0,
                         right=d["right"].astype(np.float32) / 255.0, ref=d["ref"], kicks=d["kicks"],
                         beats=d["beats"], beat_low=d["beat_low"] if "beat_low" in d else np.ones(len(d["beats"])),
                         drops=d["drops"], bpm=float(d["bpm"]), bpm_est=float(d["bpm_est"])))
    return segs


def new_engine():
    native.remove_stale_builds()
    dll, warnings = native.build()
    if warnings:
        print("compiler warnings:\n" + warnings)
    engine = native.Engine(dll)
    engine.set_grid(layouts.grid_config(layouts.load(layouts.default_path())))
    return engine


def apply_analyzer(engine, items):
    for item in items or []:
        name, _, value = item.partition("=")
        print(f"analyzer {name.strip()} = {engine.set_analyzer_param(name.strip(), float(value)):g}")


def run_segment(engine, seg, effect_index, params=None, collect_leds=False):
    """Lock-step at the audio rate. Returns per-frame features and, optionally, LED brightness."""
    engine.select_effect(effect_index)
    for k, value in (params or {}).items():
        engine.set_param(k, value)
    dt = 1.0 / AUDIO_FPS
    # Settle: a second of the segment's own start, so averages aren't measured from zero.
    for i in range(min(len(seg["t"]), int(AUDIO_FPS))):
        engine.render(-10.0 + i * dt, dt, seg["left"][i], seg["right"][i], float(seg["ref"][i]), 1.0)
    engine.select_effect(effect_index)
    for k, value in (params or {}).items():
        engine.set_param(k, value)
    rows, leds = [], []
    for i, t in enumerate(seg["t"]):
        rgb = engine.render(float(t), dt, seg["left"][i], seg["right"][i], float(seg["ref"][i]), 1.0)
        f = engine.features()
        rows.append((f["level"], f["bass"], f["mid"], f["treble"], f["bass_rise"], f["onset"], f["bass_hit"]))
        if collect_leds:
            leds.append(rgb.max(axis=1))
    return np.array(rows, np.float32), (np.array(leds, np.uint8) if collect_leds else None)


def split_on_beat(kicks, beats, period, tolerance=0.04):
    """(on-beat kicks, off-beat low hits): hard dance puts bass hits between the kicks."""
    if len(beats) == 0 or len(kicks) == 0:
        return kicks, np.array([])
    rel = (kicks - beats[0] + period / 2) % period - period / 2
    on = np.abs(rel) < tolerance
    return kicks[on], kicks[~on]


def match_events(detections, references, late=MATCH_LATE_S):
    """Greedy one-to-one matching of detection times to reference times within the lag window."""
    refs = list(references)
    used = np.zeros(len(refs), bool)
    lags = []
    for d in detections:
        best, best_j = None, -1
        for j, r in enumerate(refs):
            lag = d - r
            if used[j] or lag < -MATCH_EARLY_S or lag > late:
                continue
            if best is None or abs(lag) < abs(best):
                best, best_j = lag, j
        if best_j >= 0:
            used[best_j] = True
            lags.append(best)
    return np.array(lags)


def analyzer_metrics(seg, rows):
    t = seg["t"]
    hits = t[rows[:, 6] > 0.5]
    onsets = t[rows[:, 5] > 0.5]
    period_beat = 60.0 / seg["bpm"]
    # Scored against the beat grid, not individual detected kicks: in a DJ set the tempo is steady,
    # while distorted hard dance kicks defeat a simple kick detector. Active beats are the ones where
    # the low end hits (breakdowns excluded).
    beats = seg["beats"]
    kicks = beats[seg["beat_low"] >= ACTIVE_BEAT]
    # The grid's phase can be off by tens of ms on a track (the reference fits it to low-end hits,
    # which aren't always the kick's attack), so hits aren't judged against the grid's exact beat
    # time. Instead: find the 70 ms slice of the beat where most hits land (their lock phase), then
    # recall = active beats with a hit in that slice, precision = hits that land in it.
    lock_width = LOCK_WIDTH_S
    if len(beats) and len(hits):
        phase = (hits - beats[0]) % period_beat
        starts = np.arange(0.0, period_beat, 0.005)
        rel = (phase[None, :] - starts[:, None]) % period_beat
        counts = (rel < lock_width).sum(axis=1)
        lock = float(starts[int(np.argmax(counts))])
        in_lock = ((phase - lock) % period_beat) < lock_width
        locked_hits = hits[in_lock]
        lags = match_events(locked_hits, kicks + lock, late=lock_width) if len(kicks) else np.array([])
        off_lags = hits[~in_lock]
        latency = (lock + lock_width / 2) if lock + lock_width / 2 < period_beat / 2 else lock + lock_width / 2 - period_beat
    else:
        lags, off_lags, latency = np.array([]), hits, float("nan")
    precision = len(lags) / max(len(hits), 1)
    recall = len(lags) / max(len(kicks), 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-9)
    # Onsets on the 8th-note grid, allowing for the chain's latency.
    period = 60.0 / seg["bpm"] / 2
    if len(seg["beats"]) and len(onsets):
        phase = (onsets - (latency if np.isfinite(latency) else 0.05) - seg["beats"][0]) % period
        dist = np.minimum(phase, period - phase)
        off_grid = float(np.mean(dist > GRID_TOLERANCE_S))
    else:
        off_grid = float("nan")
    duration = float(t[-1] - t[0]) if len(t) > 1 else 1.0
    stats = {}
    for col, name in enumerate(("level", "bass", "mid", "treble")):
        v = rows[:, col]
        stats[name] = dict(p5=float(np.percentile(v, 5)), p50=float(np.percentile(v, 50)),
                           p95=float(np.percentile(v, 95)))
    return dict(kicks=len(kicks), off_beat_bass=len(off_lags), hits_on_off_beat=len(off_lags),
                hits=len(hits), precision=precision, recall=recall, f1=f1, latency_s=latency,
                onsets_per_s=len(onsets) / duration, onsets_off_grid=off_grid, bpm=seg["bpm"],
                bpm_est=seg["bpm_est"], features=stats)


def kick_train(t, kicks, lag, tau=0.12):
    train = np.zeros_like(t)
    for k in kicks:
        dt = t - (k + lag)
        train += np.where(dt >= 0, np.exp(-dt / tau), 0.0)
    return train


def effect_metrics(seg, leds):
    t = seg["t"]
    level = leds.astype(np.float32) / 255.0
    bright = level.mean(axis=1)
    jitter = float(np.abs(np.diff(level, axis=0)).mean() / (level.mean() + 0.02)) if len(level) > 1 else 0.0
    beat = float("nan")
    if len(seg["kicks"]) > 2 and bright.std() > 1e-4:
        best = -1.0
        for lag in np.arange(0.0, 0.21, 0.02):
            train = kick_train(t, seg["kicks"], lag)
            if train.std() > 0:
                best = max(best, float(np.corrcoef(bright, train)[0, 1]))
        beat = best
    return dict(mean=float(bright.mean()), p10=float(np.percentile(bright, 10)),
                p90=float(np.percentile(bright, 90)),
                contrast=float(np.percentile(bright, 90) - np.percentile(bright, 10)),
                dark=float(np.mean(bright < 0.02)), pinned=float(np.mean(level >= 0.98)), jitter=jitter,
                beat=beat)


def summarise(values):
    arr = np.array([v for v in values if v is not None and np.isfinite(v)], float)
    return float(arr.mean()) if len(arr) else float("nan")


def effect_flags(name, agg, plays_in_silence):
    flags = []
    if agg["dark"] > 0.3 and not plays_in_silence:
        flags.append("often dark")
    if agg["pinned"] > 0.15:
        flags.append("pinned at full")
    if agg["contrast"] < 0.02 + 0.25 * agg["mean"] and not plays_in_silence:
        flags.append("flat")
    if agg["jitter"] > 0.25:
        flags.append("jittery")
    if np.isfinite(agg["beat"]) and agg["beat"] < 0.15 and not plays_in_silence:
        flags.append("ignores kicks")
    if agg["spread"] > 0.5:
        flags.append("inconsistent across tracks")
    return ", ".join(flags)


def cmd_report(args):
    segs = load_segments(args.genre, args.only)
    if not segs:
        sys.exit("no imported segments match (run `import` first)")
    engine = new_engine()
    try:
        apply_analyzer(engine, args.analyzer)
        names = [n for n, _ in engine.effects()]
        extras = engine.effect_extras()
        chosen = names if args.effects == "all" else [e.strip() for e in args.effects.split(",") if e.strip()]
        chosen = [e for e in chosen if e != "Wiring test"]
        cheap = names.index("Wiring test") if "Wiring test" in names else 0
        result = dict(created=datetime.datetime.now().isoformat(timespec="seconds"),
                      analyzer={p["name"]: round(p["value"], 5) for p in engine.analyzer_params()},
                      segments={}, effects={})

        print(f"{len(segs)} segments: " + ", ".join(s["meta"]["id"] for s in segs))
        print("\nANALYZER (shared by every effect)")
        print(f"{'segment':26s} {'genre':10s} {'bpm':>5s} {'kicks':>5s} {'offb':>4s} {'hits':>5s} {'prec':>5s} {'recall':>6s} "
              f"{'F1':>5s} {'phase':>6s} {'ons/s':>5s} {'offgrid':>7s}  bass p5/p50/p95   level p5/p50/p95")
        by_genre = {}
        for seg in segs:
            rows, _ = run_segment(engine, seg, cheap)
            m = analyzer_metrics(seg, rows)
            result["segments"][seg["meta"]["id"]] = dict(genre=seg["meta"]["genre"], **m)
            by_genre.setdefault(seg["meta"]["genre"], []).append(m)
            b, lv = m["features"]["bass"], m["features"]["level"]
            print(f"{seg['meta']['id'][:26]:26s} {seg['meta']['genre'][:10]:10s} {m['bpm']:5.0f} {m['kicks']:5d} {m['off_beat_bass']:4d} "
                  f"{m['hits']:5d} {m['precision']:5.2f} {m['recall']:6.2f} {m['f1']:5.2f} "
                  f"{1000 * m['latency_s']:6.0f} {m['onsets_per_s']:5.1f} {m['onsets_off_grid']:7.2f}  "
                  f"{b['p5']:.2f}/{b['p50']:.2f}/{b['p95']:.2f}   {lv['p5']:.2f}/{lv['p50']:.2f}/{lv['p95']:.2f}")
        for genre, ms in by_genre.items():
            print(f"{'  mean: ' + genre:37s} {'':16s} {summarise(m['precision'] for m in ms):5.2f} "
                  f"{summarise(m['recall'] for m in ms):6.2f} {summarise(m['f1'] for m in ms):5.2f} "
                  f"{1000 * summarise(m['latency_s'] for m in ms):6.0f} {summarise(m['onsets_per_s'] for m in ms):5.1f} "
                  f"{summarise(m['onsets_off_grid'] for m in ms):7.2f}")

        if chosen:
            print("\nEFFECTS (defaults; tempo effects get each segment's BPM)")
            print(f"{'effect':16s} {'bright':>6s} {'contrast':>8s} {'dark':>5s} {'pinned':>6s} {'jitter':>6s} "
                  f"{'beat':>5s} {'spread':>6s}  flags")
        for name in chosen:
            if name not in names:
                print(f"{name}: no such effect")
                continue
            index = names.index(name)
            engine.select_effect(index)
            param_names = [p["name"] for p in engine.params()]
            per_seg = []
            for seg in segs:
                params = {param_names.index("bpm"): seg["bpm"]} if "bpm" in param_names else None
                _, leds = run_segment(engine, seg, index, params, collect_leds=True)
                per_seg.append(effect_metrics(seg, leds))
            means = [m["mean"] for m in per_seg]
            agg = {k: summarise(m[k] for m in per_seg) for k in per_seg[0]}
            agg["spread"] = float(np.std(means) / (np.mean(means) + 0.02))
            flags = effect_flags(name, agg, extras[index]["plays_in_silence"])
            result["effects"][name] = dict(aggregate=agg, per_segment={s["meta"]["id"]: m for s, m in zip(segs, per_seg)})
            print(f"{name[:16]:16s} {agg['mean']:6.2f} {agg['contrast']:8.2f} {agg['dark']:5.2f} {agg['pinned']:6.2f} "
                  f"{agg['jitter']:6.2f} {agg['beat']:5.2f} {agg['spread']:6.2f}  {flags}")
    finally:
        engine.close()

    if args.compare:
        compare(result, args.compare)
    if args.save:
        RESULTS.mkdir(parents=True, exist_ok=True)
        path = RESULTS / f"{args.save}.json"
        path.write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(f"\nsaved {path.relative_to(ROOT)}")


def compare(result, name):
    path = RESULTS / f"{name}.json"
    if not path.exists():
        print(f"\nno saved result '{name}' to compare with")
        return
    old = json.loads(path.read_text(encoding="utf-8"))
    print(f"\nCHANGE vs {name} ({old['created']})")
    changed = {k: (old["analyzer"].get(k), v) for k, v in result["analyzer"].items() if old["analyzer"].get(k) != v}
    if changed:
        print("  analyzer: " + ", ".join(f"{k} {'(new)' if a is None else format(a, 'g')} -> {b:g}"
                                          for k, (a, b) in changed.items()))
    shared = [s for s in result["segments"] if s in old["segments"]]
    for key in ("f1", "precision", "recall", "latency_s", "onsets_per_s", "onsets_off_grid"):
        a = summarise(old["segments"][s][key] for s in shared)
        b = summarise(result["segments"][s][key] for s in shared)
        print(f"  {key:16s} {a:7.3f} -> {b:7.3f}  ({b - a:+.3f})")
    for name, now in result["effects"].items():
        if name not in old["effects"]:
            continue
        was = old["effects"][name]["aggregate"]
        deltas = ", ".join(f"{k} {now['aggregate'][k] - was[k]:+.2f}" for k in
                           ("mean", "contrast", "dark", "pinned", "jitter", "beat", "spread")
                           if np.isfinite(now["aggregate"][k]) and np.isfinite(was[k])
                           and abs(now["aggregate"][k] - was[k]) >= 0.01)
        if deltas:
            print(f"  {name:16s} {deltas}")


# ---------------------------------------------------------------------------------------- suggest
def scan_track(path, chunk_s=40.0, overlap_s=4.0):
    """Kick times over a whole track, analysed in overlapping chunks to keep memory small."""
    import soundfile as sf
    info = sf.info(str(path))
    duration = info.frames / info.samplerate
    kicks = []
    start = 0.0
    while start < duration - 1.0:
        stop = min(duration, start + chunk_s)
        stereo, fs = read_audio(path, start, stop)
        if stereo.shape[1] > fs:
            labels = reference_labels(stereo, fs)
            for k in labels["kicks"] + start:
                if not kicks or k - kicks[-1] > 0.1:
                    kicks.append(float(k))
        start = stop - overlap_s if stop < duration else duration
    kicks = np.array(sorted(set(np.round(kicks, 3))))
    intervals = np.diff(kicks)
    beat = intervals[(intervals > 0.3) & (intervals < 0.65)]
    bpm = 60.0 / float(np.median(beat)) if len(beat) else None
    return duration, kicks, bpm


def suggest_segments(path, genre, duration, kicks, bpm, length=30.0):
    """A groove section (the longest run of steady kicks) and, for each breakdown of 8 s or more
    between kick sections, a build-and-drop segment around the moment the kicks return."""
    slug = "".join(ch if ch.isalnum() else "_" for ch in pathlib.Path(path).stem.lower()).strip("_")[:24]
    out = []
    if len(kicks) < 8:
        return out
    gaps = np.diff(kicks)
    breaks = np.nonzero(gaps > 1.5)[0]
    runs = np.split(np.arange(len(kicks)), breaks + 1)
    longest = max(runs, key=lambda r: kicks[r[-1]] - kicks[r[0]])
    first, last = kicks[longest[0]], kicks[longest[-1]]
    if last - first >= length:
        start = round((first + last) / 2 - length / 2, 1)
        out.append(dict(id=f"{genre}_{slug}_groove", file=str(path), start=start, duration=length, genre=genre,
                        section="groove", bpm=round(bpm, 2) if bpm else None, drops=[]))
    n = 0
    for i in breaks:
        gap_start, drop = kicks[i], kicks[i + 1]
        if drop - gap_start < 8.0 or gap_start < 16.0 or drop > duration - 10.0:
            continue
        n += 1
        start = round(max(0.0, drop - 16.0), 1)
        out.append(dict(id=f"{genre}_{slug}_drop{n}", file=str(path), start=start,
                        duration=min(32.0, round(duration - start, 1)), genre=genre, section="build+drop",
                        bpm=round(bpm, 2) if bpm else None, drops=[round(drop, 2)]))
    return out


def cmd_suggest(args):
    audio_dir, segments = load_manifest() if MANIFEST.exists() else ("", [])
    proposals = []
    for name in args.files:
        path = pathlib.Path(name)
        if not path.is_absolute() and audio_dir:
            path = pathlib.Path(audio_dir) / path
        if not path.exists():
            print(f"missing: {path}")
            continue
        started = time.perf_counter()
        duration, kicks, bpm = scan_track(path)
        found = suggest_segments(path, args.genre, duration, kicks, bpm)
        bpm_text = f"{bpm:.1f} BPM" if bpm else "no steady kick"
        print(f"{path.name}: {duration / 60:.1f} min, {len(kicks)} kicks, {bpm_text} "
              f"({time.perf_counter() - started:.0f} s)")
        for seg in found:
            drops = f", drop at {seg['drops'][0]:.1f} s" if seg["drops"] else ""
            print(f"  {seg['id']:40s} {seg['section']:10s} {seg['start']:6.1f} s + {seg['duration']:.0f} s{drops}")
        proposals.extend(found)
    if args.add and proposals:
        known = {s["id"] for s in segments}
        added = [p for p in proposals if p["id"] not in known]
        data = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else dict(audio_dir="", segments=[])
        data["segments"].extend(added)
        MANIFEST.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"\nadded {len(added)} segments to {MANIFEST.relative_to(ROOT)} (review the times, then run import)")


def cmd_chunk(args):
    """A long recording (a DJ set has no clean boundaries) as back-to-back segments."""
    import soundfile as sf
    path = pathlib.Path(args.file)
    info = sf.info(str(path))
    duration = info.frames / info.samplerate
    prefix = args.prefix or "".join(ch if ch.isalnum() else "_" for ch in path.stem.lower()).strip("_")
    data = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else dict(audio_dir="", segments=[])
    known = {s["id"] for s in data["segments"]}
    added = 0
    start = args.skip
    k = 0
    while start + args.length <= duration:
        seg_id = f"{prefix}_{k:03d}"
        if seg_id not in known:
            data["segments"].append(dict(id=seg_id, file=str(path.resolve()), start=round(start, 2),
                                         duration=args.length, genre=args.genre, section="set", drops=[]))
            added += 1
        start += args.length
        k += 1
    MANIFEST.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"{path.name}: {duration / 60:.1f} min -> {k} segments of {args.length:g} s ({added} new) "
          f"in {MANIFEST.relative_to(ROOT)}")


# ------------------------------------------------------------------------------------------ sweep
def cmd_sweep(args):
    segs = load_segments(args.genre, args.only)
    if not segs:
        sys.exit("no imported segments match (run `import` first)")
    grid = {
        "bass_hit_rise": [0.03, 0.05, 0.07, 0.1, 0.14],
        "bass_hit_refractory_s": [0.12, 0.2, 0.28],
        "range_average_s": [0.2, 0.4, 0.8],
    }
    for item in args.grid or []:
        name, _, values = item.partition("=")
        grid[name.strip()] = [float(v) for v in values.split(",")]
    engine = new_engine()
    try:
        apply_analyzer(engine, args.analyzer)
        cheap = [n for n, _ in engine.effects()].index("Wiring test")
        names = list(grid)
        combos = list(itertools.product(*(grid[n] for n in names)))
        print(f"sweeping {len(combos)} combinations over {len(segs)} segments: " +
              ", ".join(f"{n} {grid[n]}" for n in names))
        started = time.perf_counter()
        scores = []
        for combo in combos:
            for n, v in zip(names, combo):
                engine.set_analyzer_param(n, v)
            ms = [analyzer_metrics(seg, run_segment(engine, seg, cheap)[0]) for seg in segs]
            scores.append((summarise(m["f1"] for m in ms), summarise(m["precision"] for m in ms),
                           summarise(m["recall"] for m in ms), summarise(m["latency_s"] for m in ms),
                           min(m["f1"] for m in ms), combo))
        scores.sort(key=lambda s: (s[0], s[4]), reverse=True)
        print(f"done in {time.perf_counter() - started:.0f} s\n")
        print(f"{'F1':>5s} {'worst':>5s} {'prec':>5s} {'recall':>6s} {'phase':>6s}  settings")
        for f1, prec, rec, lat, worst, combo in scores[:args.top]:
            print(f"{f1:5.2f} {worst:5.2f} {prec:5.2f} {rec:6.2f} {1000 * lat:6.0f}  " +
                  ", ".join(f"{n}={v:g}" for n, v in zip(names, combo)))
    finally:
        engine.close()


# --------------------------------------------------------------------------------------- selftest
def synth_track(fs=44100, bpm=128.0, seconds=40.0, seed=3):
    """A dense, limited club loop with known kick times: kick on every beat, clap on 2 and 4,
    off-beat open hats, a side-chained bass line, a pad, and a breakdown (no kick) from 24-32 s."""
    rng = np.random.default_rng(seed)
    n = int(fs * seconds)
    t = np.arange(n) / fs
    x = np.zeros((2, n), np.float32)
    beat = 60.0 / bpm
    kicks = []
    for k in range(int(seconds / beat)):
        start = k * beat
        if 24.0 <= start < 32.0:
            continue
        kicks.append(start)
        i0 = int(start * fs)
        m = min(n - i0, int(0.35 * fs))
        tt = np.arange(m) / fs
        freq = 45 + 90 * np.exp(-tt * 35)
        kick = np.sin(2 * np.pi * np.cumsum(freq) / fs) * np.exp(-tt * 9)
        x[:, i0:i0 + m] += 0.9 * kick
        if k % 4 in (1, 3):
            c = min(n - i0, int(0.2 * fs))
            clap = rng.normal(0, 1, c) * np.exp(-np.arange(c) / fs * 25)
            x[:, i0:i0 + c] += 0.25 * clap
        h0 = int((start + beat / 2) * fs)
        if h0 < n:
            c = min(n - h0, int(0.12 * fs))
            hat = np.diff(rng.normal(0, 1, c + 1)) * np.exp(-np.arange(c) / fs * 30)
            x[0, h0:h0 + c] += 0.12 * hat
            x[1, h0:h0 + c] += 0.09 * hat
    phase = (t % beat) / beat
    duck = np.clip(phase * 4, 0.2, 1.0)
    bass = np.sign(np.sin(2 * np.pi * 55 * t)) * 0.18 * duck
    pad = 0.08 * (np.sin(2 * np.pi * 220 * t) + np.sin(2 * np.pi * 277.2 * t) + np.sin(2 * np.pi * 329.6 * t))
    x += bass + pad
    x = np.tanh(2.2 * x) / np.tanh(2.2)  # a heavy limiter, like a mastered club track
    return (0.95 * x / np.abs(x).max()).astype(np.float32), fs, np.array(kicks)


def cmd_selftest(args):
    import soundfile as sf
    audio_dir = CAL / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    x, fs, truth = synth_track()
    path = audio_dir / "_selftest_128.wav"
    sf.write(str(path), x.T, fs)
    start, duration = 4.0, 34.0
    seg = dict(id="_selftest_128", file=str(path), start=start, duration=duration, genre="selftest")
    out, frames, labels, kicks, beats, _ = import_segment(seg, audio_dir)
    truth = truth[(truth >= start) & (truth <= start + duration)] - start
    lags = match_events(kicks, truth)
    failures = []

    def check(label, ok, detail):
        print(f"  {'PASS' if ok else 'FAIL'}  {label}: {detail}")
        if not ok:
            failures.append(label)

    print(f"generated {path.relative_to(ROOT)}; imported {frames} frames")
    check("BPM estimate", abs(labels["bpm_est"] - 128) < 1.0, f"{labels['bpm_est']:.2f} (true 128)")
    check("reference found the kicks", len(lags) >= 0.95 * len(truth) and len(kicks) <= len(truth) + 2,
          f"{len(lags)}/{len(truth)} matched, {len(kicks)} detected")
    check("reference kick timing", len(lags) and np.abs(lags).max() < 0.02,
          f"max error {1000 * np.abs(lags).max():.1f} ms" if len(lags) else "none matched")
    check("beat grid lands on the kicks", len(beats) and np.min(np.abs(beats[:, None] - truth[None, :]), axis=0).max() < 0.03,
          f"worst {1000 * np.min(np.abs(beats[:, None] - truth[None, :]), axis=0).max():.1f} ms")

    engine = new_engine()
    try:
        seg_data = load_segments(only="_selftest_128")[0]
        cheap = [n for n, _ in engine.effects()].index("Wiring test")
        m = analyzer_metrics(seg_data, run_segment(engine, seg_data, cheap)[0])
        print(f"  analyzer on it: bass hits F1 {m['f1']:.2f} (precision {m['precision']:.2f}, recall "
              f"{m['recall']:.2f}), latency {1000 * m['latency_s']:.0f} ms, {m['onsets_per_s']:.1f} onsets/s")
    finally:
        engine.close()
    out.unlink()
    print(f"\n{'selftest passed' if not failures else 'FAILED: ' + ', '.join(failures)}")
    return 1 if failures else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("import", help="decode manifest segments into band recordings + labels")
    p.add_argument("--only", help="comma-separated segment ids")
    for name in ("report", "sweep"):
        p = sub.add_parser(name)
        p.add_argument("--genre", help="comma-separated genres from the manifest")
        p.add_argument("--only", help="comma-separated segment ids")
        p.add_argument("--analyzer", action="append", metavar="NAME=VALUE", help="override an analyzer setting")
        if name == "report":
            p.add_argument("--effects", default="all", help="'all', '' (analyzer only) or comma-separated names")
            p.add_argument("--save", help="save results as calibration/results/NAME.json")
            p.add_argument("--compare", help="compare with calibration/results/NAME.json")
        else:
            p.add_argument("--grid", action="append", metavar="NAME=V1,V2,..", help="replace or add a sweep axis")
            p.add_argument("--top", type=int, default=12)
    p = sub.add_parser("suggest", help="scan whole tracks and propose groove and build+drop segments")
    p.add_argument("genre", help="genre label for the proposals, e.g. house, techno, hard_dance")
    p.add_argument("files", nargs="+", help="audio files (relative to the manifest's audio_dir, or absolute)")
    p.add_argument("--add", action="store_true", help="append the proposals to calibration/segments.json")
    p = sub.add_parser("chunk", help="add a long recording (a DJ set) as back-to-back segments")
    p.add_argument("file")
    p.add_argument("--genre", required=True)
    p.add_argument("--length", type=float, default=30.0)
    p.add_argument("--skip", type=float, default=0.0, help="seconds to skip at the start")
    p.add_argument("--prefix", help="segment id prefix (default: the file name)")
    sub.add_parser("selftest", help="check the importer and reference detector on a generated track")
    args = ap.parse_args()
    commands = {"import": cmd_import, "report": cmd_report, "sweep": cmd_sweep, "suggest": cmd_suggest, "chunk": cmd_chunk,
                "selftest": cmd_selftest}
    return commands[args.command](args) or 0


if __name__ == "__main__":
    sys.exit(main())

"""Profile a music library: what its kicks, snares, hats and bass notes look like to the ceiling,
and how well any detector could find them.

The analyzer has to find drums in 32 band levels. This tool answers, with numbers from the DJ's own
tracks: what is actually in the music, which bands show each kind of hit, how well the current
analyzer finds them, how well the best simple detector could, and whether a detector is limited by
its tuning or by the signal it is given.

    .venv-labels/Scripts/python.exe sim/separate_stems.py "C:/Users/garre/Music/TestTracks"   # once: stems (GPU)
    python sim/music_profile.py scan "C:/Users/garre/Music/TestTracks"     # labels + the Teensy's view, per track
    python sim/music_profile.py library                                    # what is in the music
    python sim/music_profile.py report --save tech_house                   # detectability, analyzer scores, figures
    python sim/music_profile.py report --analyzer bass_hit_rise=0.06 --compare tech_house
    python sim/music_profile.py plot "mau_p_neck*" --at 2:00               # check labels by eye (PNG)
    python sim/music_profile.py audition "mau_p_neck*" --at 2:00           # ... and by ear (clicks over the music)
    python sim/music_profile.py selftest                                   # the labeller on a generated track

How it works (calibration/README.md has the full description):
- Labels come from source-separated stems (music_labels.py), not from the mix.
- `scan` also runs the whole track through sim/dsp.py and keeps three views of it at the Teensy's
  86 frames/s, called taps:
    levels   what the analyzer gets today: 32 bands, smoothed, auto-gained, gamma, 8 bits
    raw      the firmware's band powers in dB before any of that (it has them; it doesn't send them)
    fast     8 bands from a 512-sample window (12 ms instead of 46): what a second, short FFT would see
- `report` scores the analyzer's own outputs, and a family of simple detectors on each tap: the mean
  rise over k frames of a run of bands, against a threshold. A detector no better on `raw` than on
  `levels` says tune it; much better says move detection ahead of the smoothing.

Nothing here is committed except reports: stems and per-track caches live in calibration/library/.
"""

import argparse
import datetime
import fnmatch
import json
import multiprocessing
import pathlib
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))

import dsp  # noqa: E402
import layout as layouts  # noqa: E402
import music_labels as ml  # noqa: E402
from separate_stems import STEMS, find_tracks, track_id  # noqa: E402

LIBRARY = ROOT / "calibration" / "library"
TRACKS = LIBRARY / "tracks"
RESULTS = ROOT / "calibration" / "results"
PYTHON_HINT = "python sim/music_profile.py"
CACHE_VERSION = 1

FAST_N = 512
FAST_EDGES = (1, 2, 3, 6, 12, 24, 47, 93, 186)  # bins of the 512-sample FFT (86 Hz each): 8 bands
DB_FLOOR, DB_STEP = -120.0, 0.5                 # u8 storage of dB values
SECTION_KINDS = ("groove", "break", "build")

# Scoring: a detection counts for a hit when it lands in this window around the hit's true time.
# The light has to look on time: past ~100 ms a flash reads as late.
MATCH_EARLY_S = 0.02
MATCH_LATE_S = 0.10
REFRACTORY_FRAMES = 6    # 70 ms: detections closer than this to a bigger one are the same detection
MIN_STRENGTH = 0.5       # hits weaker than this (of the track's typical hit) are neither required nor penalised
FLUX_LAGS = (1, 2, 3, 4, 6)
WIDTHS = {32: (1, 2, 3, 4, 6, 8, 12, 16, 24, 32), 8: (1, 2, 3, 4, 6, 8)}
THRESHOLDS = {"levels": np.geomspace(0.003, 0.8, 56), "raw dB": np.geomspace(0.3, 60.0, 56),
              "raw amp": np.geomspace(0.003, 2.0, 56), "fast dB": np.geomspace(0.3, 60.0, 56),
              "fast amp": np.geomspace(0.003, 2.0, 56)}


# ------------------------------------------------------------------------------------------ scan
def to_db_u8(power):
    with np.errstate(divide="ignore"):
        db = 10.0 * np.log10(np.maximum(power, 1e-30))
    return np.clip(np.round((db - DB_FLOOR) / DB_STEP), 0, 255).astype(np.uint8)


def from_db_u8(q):
    return q.astype(np.float32) * DB_STEP + DB_FLOOR


def teensy_view(stereo, fs, chunk=2048):
    """The track as the Teensy sees it. Frame k covers samples [k*hop, k*hop + n) and is stamped with
    the time its last sample arrives, which is when the Teensy could first know about it."""
    proc = dsp.BandProcessor(fs)
    n, hop = proc.n, proc.hop
    count = (stereo.shape[1] - n) // hop + 1
    fast_window = np.hanning(FAST_N).astype(np.float32)
    fast_scale = 1.0 / (0.09375 * FAST_N * FAST_N)
    levels = np.empty((2, count, dsp.NUM_BANDS), np.uint8)
    raw = np.empty((count, dsp.NUM_BANDS), np.uint8)
    fast = np.empty((count, len(FAST_EDGES) - 1), np.uint8)
    ref = np.empty(count, np.float32)
    edges = np.array(FAST_EDGES)
    for s in range(0, count, chunk):
        e = min(count, s + chunk)
        idx = np.arange(n)[None, :] + hop * np.arange(s, e)[:, None]
        frames = stereo[:, idx]                                   # (2, frames, n)
        x = frames - frames.mean(axis=2, keepdims=True)
        spectrum = np.abs(np.fft.rfft(x * proc.window, axis=2)[:, :, : n // 2]) ** 2
        cum = np.concatenate([np.zeros((2, e - s, 1)), np.cumsum(spectrum, axis=2)], axis=2)
        power = (cum[:, :, proc.edges[1:]] - cum[:, :, proc.edges[:-1]]) * proc.power_scale
        raw[s:e] = to_db_u8(power.mean(axis=0))
        tail = x[:, :, -FAST_N:].mean(axis=0)
        tail = tail - tail.mean(axis=1, keepdims=True)
        spectrum = np.abs(np.fft.rfft(tail * fast_window, axis=1)) ** 2
        cum = np.concatenate([np.zeros((e - s, 1)), np.cumsum(spectrum, axis=1)], axis=1)
        fast[s:e] = to_db_u8((cum[:, edges[1:]] - cum[:, edges[:-1]]) * fast_scale)
        for k in range(s, e):
            out, ref_db = proc.process_power(power[:, k - s])
            levels[:, k] = np.round(out * 255.0)
            ref[k] = ref_db
    t = ((np.arange(count) * hop + n) / fs).astype(np.float32)
    return dict(t=t, levels=levels, raw=raw, fast=fast, ref=ref, hop=hop, n=n, dsp_params=proc.params)


def stem_levels(stems, fs, t, hop):
    """Each stem's level in dB (u8) over the hop ending at each Teensy frame: who is playing when."""
    out = np.zeros((len(t), len(stems)), np.uint8)
    for j, stem in enumerate(stems):
        energy = np.concatenate([[0.0], np.cumsum(stem.astype(np.float64) ** 2)])
        stop = np.clip(np.round(t * fs).astype(int), 0, len(stem))
        start = np.clip(stop - hop, 0, len(stem))
        out[:, j] = to_db_u8((energy[stop] - energy[start]) / hop)
    return out


def scan_track(job):
    path, mode = job
    import soundfile as sf
    tid = track_id(path)
    out = TRACKS / f"{tid}.npz"
    stem_dir = STEMS / tid
    if out.exists() and mode == "new":
        return tid, "cached", 0.0
    if not all((stem_dir / f"{s}.flac").exists() for s in ("drums", "bass", "vocals")):
        return tid, "no stems (run separate_stems.py)", 0.0
    started = time.perf_counter()
    x, fs = sf.read(str(path), dtype="float32", always_2d=True)
    stereo = np.ascontiguousarray(x.T if x.shape[1] > 1 else np.repeat(x.T, 2, axis=0))[:2]
    stems = {}
    for s in ("drums", "bass", "vocals"):
        stem, stem_fs = sf.read(str(stem_dir / f"{s}.flac"), dtype="float32")
        if stem_fs != fs:  # stems are always 44.1 kHz; put them on the file's clock
            stem = np.interp(np.arange(int(len(stem) * fs / stem_fs)) * stem_fs / fs, np.arange(len(stem)), stem).astype(np.float32)
        stems[s] = stem
    n = min(stereo.shape[1], *(len(v) for v in stems.values()))
    stereo = stereo[:, :n]
    stems = {k: v[:n] for k, v in stems.items()}

    labels = ml.label_track(stereo.mean(axis=0), stems, fs)
    if out.exists() and mode == "relabel":   # the Teensy's view doesn't depend on the labels: keep it
        old = np.load(out)
        view = {k: old[k] for k in ("t", "levels", "raw", "fast", "ref")}
        view.update(dsp_params=json.loads(str(old["meta"]))["dsp_params"], hop=dsp.BandProcessor(fs).hop)
    else:
        view = teensy_view(stereo, fs)
    grid, parts = labels["grid"], labels["sections"]
    meta = dict(id=tid, file=pathlib.Path(path).name, duration=labels["duration"], sample_rate=fs,
                bpm=grid["bpm"], drift_ms=grid["drift_ms"], locked=grid["locked"], bar_phase=labels["bar_phase"],
                bar_phase_from=labels["bar_phase_from"], dsp_params=view["dsp_params"], version=CACHE_VERSION,
                thresholds={c: labels["events"][c]["threshold"] for c in ml.CLASSES},
                candidates={c: labels["events"][c]["candidates"] for c in ml.CLASSES},
                scanned=datetime.datetime.now().isoformat(timespec="seconds"))
    arrays = dict(t=view["t"], levels=view["levels"], raw=view["raw"], fast=view["fast"], ref=view["ref"],
                  stems=stem_levels([stems["drums"], stems["bass"], stems["vocals"]], fs, view["t"], view["hop"]),
                  beats=grid["beats"], kick_on=parts["kick_on"], drops=parts["drops"],
                  sections=np.array([(a, b, SECTION_KINDS.index(k)) for a, b, k in parts["sections"]], int).reshape(-1, 3))
    for c in ml.CLASSES:
        arrays[f"{c}_t"] = labels["events"][c]["t"]
        arrays[f"{c}_s"] = labels["events"][c]["strength"]
    TRACKS.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, meta=json.dumps(meta), **arrays)
    return tid, "scanned", time.perf_counter() - started


def cmd_scan(args):
    paths = find_tracks(args.inputs, args.only)
    if not paths:
        sys.exit("no audio files found")
    mode = "force" if args.force else "relabel" if args.relabel else "new"
    jobs = [(str(p), mode) for p in paths]
    started = time.perf_counter()
    counts = {}
    with multiprocessing.Pool(args.jobs) as pool:
        for n, (tid, status, took) in enumerate(pool.imap_unordered(scan_track, jobs), 1):
            counts[status] = counts.get(status, 0) + 1
            print(f"[{n}/{len(jobs)}] {tid[:60]:60s} {status}" + (f" ({took:.0f} s)" if took else ""), flush=True)
    print(f"\n{', '.join(f'{v} {k}' for k, v in counts.items())} in {time.perf_counter() - started:.0f} s")


# ------------------------------------------------------------------------------------- load cache
def load_tracks(only=None):
    tracks = []
    for path in sorted(TRACKS.glob("*.npz")):
        if only and not any(fnmatch.fnmatch(path.stem, pat.strip().lower()) for pat in only.split(",")):
            continue
        d = np.load(path)
        track = {k: d[k] for k in d.files if k != "meta"}
        track["meta"] = json.loads(str(d["meta"]))
        track["id"] = track["meta"]["id"]
        tracks.append(track)
    if not tracks:
        sys.exit(f"no scanned tracks match (run `{PYTHON_HINT} scan <folder>` first)")
    return tracks


def section_beats(track, kind):
    rows = track["sections"]
    return int(sum(b - a for a, b, k in rows if SECTION_KINDS[k] == kind))


def targets(track, name):
    """(times a detector must find, times it may find without penalty)."""
    t, s = track[f"{name}_t"], track[f"{name}_s"]
    return t[s >= MIN_STRENGTH], t[s < MIN_STRENGTH]


# ---------------------------------------------------------------------------------------- library
def beat_positions(track, name, slots=4):
    """Counts of a class's hits by 16th-note position in the beat (slot 0 is on the beat)."""
    beats = track["beats"]
    t = targets(track, name)[0]
    if len(beats) < 8 or len(t) == 0:
        return np.zeros(slots, int), 0
    k = np.clip(np.searchsorted(beats, t) - 1, 0, len(beats) - 2)
    frac = (t - beats[k]) / (beats[k + 1] - beats[k])
    slot = np.round(frac * slots)
    on_grid = np.abs(frac * slots - slot) < 0.25
    return np.bincount(slot[on_grid].astype(int) % slots, minlength=slots), int((~on_grid).sum())


def kick_contrast(track):
    """How far each kick lifts the mix's low end, in dB: the raw tap's bands under 150 Hz, their peak
    in the 60 ms after the kick over their level in the 35 ms before it. A rolling bass line that
    fills the gaps between kicks pulls this towards 0: the kick is there but the low end barely moves."""
    kicks = targets(track, "kick")[0]
    if len(kicks) < 8:
        return np.zeros(0)
    low = (dsp.BandProcessor(44100).band_edges_hz[:-1] < 150.0)
    power = (10.0 ** (from_db_u8(track["raw"][:, low]) / 10.0)).sum(axis=1)
    t = track["t"]
    k = np.searchsorted(t, kicks)       # first frame that has the kick in it
    k = k[(k > 4) & (k < len(t) - 6)]
    after = np.max([power[k + j] for j in range(0, 6)], axis=0)
    before = np.mean([power[k - j] for j in range(1, 4)], axis=0)
    return 10.0 * np.log10((after + 1e-30) / (before + 1e-30))


def cmd_library(args):
    tracks = load_tracks(args.only)
    print(f"{len(tracks)} tracks, {sum(t['meta']['duration'] for t in tracks) / 60:.0f} min\n")
    print(f"{'track':44s} {'bpm':>7s} {'lock':>5s} {'drift':>5s} {'groove':>6s} {'drops':>5s}  "
          f"{'kick':>5s} {'snare':>5s} {'hat':>5s} {'bass':>5s}  {'kick lift':>9s}  notes")
    print(f"{'':44s} {'':7s} {'':5s} {'ms':>5s} {'share':>6s} {'':5s}  {'(strong hits per groove beat)':>23s}  {'dB p10/p50':>9s}")
    rows = []
    for tr in tracks:
        m = tr["meta"]
        groove = section_beats(tr, "groove")
        beats = max(len(tr["beats"]), 1)
        rate = {c: len(targets(tr, c)[0]) / max(groove, 1) for c in ml.CLASSES}
        lift = kick_contrast(tr)
        notes = []
        if not np.isfinite(m["locked"]) or m["locked"] < 0.8:
            notes.append("kicks off the grid")
        if m["drift_ms"] > 15:
            notes.append("tempo wanders")
        if groove / beats < 0.4:
            notes.append("mostly no kick")
        if rate["kick"] > 1.3 or (groove and rate["kick"] < 0.8):
            notes.append("not four-on-the-floor")
        rows.append(dict(id=m["id"], bpm=m["bpm"], locked=m["locked"], groove_share=groove / beats,
                         drops=len(tr["drops"]), rates=rate, lift=lift, notes=notes))
        lift_text = f"{np.percentile(lift, 10):4.1f}/{np.percentile(lift, 50):4.1f}" if len(lift) else "    -"
        print(f"{m['id'][:44]:44s} {m['bpm']:7.2f} {m['locked']:5.2f} {m['drift_ms']:5.1f} {groove / beats:6.2f} "
              f"{len(tr['drops']):5d}  {rate['kick']:5.2f} {rate['snare']:5.2f} {rate['hat']:5.2f} {rate['bass']:5.2f}  "
              f"{lift_text:>9s}  {', '.join(notes)}")

    bpms = np.array([r["bpm"] for r in rows])
    print(f"\nBPM: median {np.median(bpms):.0f}, range {bpms.min():.0f}-{bpms.max():.0f}; "
          + ", ".join(f"{lo}-{lo + 5}: {int(((bpms >= lo) & (bpms < lo + 5)).sum())}" for lo in range(85, 180, 5)
                      if ((bpms >= lo) & (bpms < lo + 5)).any()))
    print("\nWhere in the beat the hits fall (share of strong hits; 16th notes: on the beat, e, &, a):")
    for c in ml.CLASSES:
        counts = np.sum([beat_positions(tr, c)[0] for tr in tracks], axis=0)
        off = sum(beat_positions(tr, c)[1] for tr in tracks)
        total = counts.sum() + off
        print(f"  {c:6s} {total:7d} hits: " + "  ".join(f"{n}: {v / max(total, 1):5.1%}" for n, v in zip(("beat", "e", "&", "a"), counts))
              + f"  between 16ths: {off / max(total, 1):5.1%}")
    lifts = np.concatenate([r["lift"] for r in rows if len(r["lift"])])
    print(f"\nKick lift (how far a kick raises the mix's low end, raw tap): p10 {np.percentile(lifts, 10):.1f} dB, "
          f"median {np.median(lifts):.1f} dB, p90 {np.percentile(lifts, 90):.1f} dB; "
          f"{np.mean(lifts < 3.0):.0%} of kicks lift it less than 3 dB")


# ---------------------------------------------------------------------------------------- scoring
def tap_arrays(track):
    """{tap name: (frames, bands) float32} of each view a detector could be given.

    dB taps are relative to the auto-gain reference and floored 60 dB below it, so a rise means the
    same at any volume and silence doesn't flicker. amp taps are the same in linear amplitude, where
    a side-chained bass line swelling back reads as a slow small rise instead of a big one."""
    ref = track["ref"][:, None]
    out = {"levels": track["levels"].astype(np.float32).mean(axis=0) / 255.0}
    for name, key in (("raw", "raw"), ("fast", "fast")):
        db = np.clip(from_db_u8(track[key]) - ref, -60.0, 20.0)
        out[f"{name} dB"] = db
        out[f"{name} amp"] = 10.0 ** (db / 20.0)
    return out


def band_ranges(bands):
    return [(lo, lo + w) for w in WIDTHS[bands] for lo in range(0, bands - w + 1)]


def flux_features(x, lag, ranges):
    """(frames, len(ranges)): the mean rise over `lag` frames of each run of bands."""
    rise = np.zeros_like(x)
    rise[lag:] = np.maximum(x[lag:] - x[:-lag], 0.0)
    cum = np.concatenate([np.zeros((len(x), 1), np.float32), np.cumsum(rise, axis=1)], axis=1)
    return np.stack([(cum[:, hi] - cum[:, lo]) / (hi - lo) for lo, hi in ranges], axis=1)


def peak_mask(f):
    """True where each column has a local maximum that nothing within REFRACTORY_FRAMES beats."""
    best = f.copy()
    for shift in range(1, REFRACTORY_FRAMES + 1):
        best[shift:] = np.maximum(best[shift:], f[:-shift])
        best[:-shift] = np.maximum(best[:-shift], f[shift:])
    mask = (f >= best) & (f > 0)
    mask[1:] &= ~(mask[:-1] & (f[1:] == f[:-1]))   # a flat top counts once
    return mask


def score_peaks(t_peaks, values, must, may, thresholds):
    """Counts per threshold for one detector on one track: (hits found, detections that count).

    Each required hit is credited with the biggest peak in its window; peaks at optional hits are
    ignored; every other peak is a false detection once the threshold drops below it."""
    def owner(times):
        if len(times) == 0:
            return np.full(len(t_peaks), -1)
        j = np.searchsorted(times, t_peaks + MATCH_EARLY_S) - 1
        ok = (j >= 0) & (t_peaks - times[np.clip(j, 0, len(times) - 1)] <= MATCH_LATE_S)
        return np.where(ok, j, -1)

    own = owner(must)
    best = np.zeros(len(must), np.float32)
    np.maximum.at(best, own[own >= 0], values[own >= 0])
    free = (own < 0) & (owner(may) < 0)
    sorted_best = np.sort(best)
    found = len(best) - np.searchsorted(sorted_best, thresholds, side="right")
    false = len(values[free]) - np.searchsorted(np.sort(values[free]), thresholds, side="right")
    return found, found + false


def f1_of(found, detections, wanted):
    precision = found / np.maximum(detections, 1)
    recall = found / np.maximum(wanted, 1)
    return 2 * precision * recall / np.maximum(precision + recall, 1e-9), precision, recall


def sweep_track(path):
    """All simple detectors on one track: {tap: found (lags, ranges, classes, thresholds), detections (...)}."""
    d = np.load(path)
    track = {k: d[k] for k in d.files if k != "meta"}
    t = track["t"].astype(np.float64)
    goals = {c: targets(track, c) for c in ml.CLASSES}
    out = {}
    for tap, x in tap_arrays(track).items():
        ranges = band_ranges(x.shape[1])
        thresholds = THRESHOLDS[tap]
        found = np.zeros((len(FLUX_LAGS), len(ranges), len(ml.CLASSES), len(thresholds)), np.int32)
        detections = np.zeros_like(found)
        for a, lag in enumerate(FLUX_LAGS):
            f = flux_features(x, lag, ranges)
            mask = peak_mask(f)
            for b in range(len(ranges)):
                idx = np.nonzero(mask[:, b])[0]
                for c, name in enumerate(ml.CLASSES):
                    found[a, b, c], detections[a, b, c] = score_peaks(t[idx], f[idx, b], *goals[name], thresholds)
        out[tap] = (found, detections)
    wanted = np.array([len(goals[c][0]) for c in ml.CLASSES])
    return path.stem, out, wanted


def first_crossings(t, f, threshold, must):
    """Delay from each required hit to the first frame in its window where f is over the threshold."""
    lags = []
    over = np.nonzero(f > threshold)[0]
    t_over = t[over]
    for hit in must:
        k = np.searchsorted(t_over, hit - MATCH_EARLY_S)
        if k < len(t_over) and t_over[k] - hit <= MATCH_LATE_S:
            lags.append(t_over[k] - hit)
    return np.array(lags)


def describe_range(tap, lo, hi):
    if tap.startswith("fast"):
        hz = np.array(FAST_EDGES) * 44100.0 / FAST_N
    else:
        hz = dsp.BandProcessor(44100).band_edges_hz
    fmt = lambda f: f"{f / 1000:.1f}k" if f >= 1000 else f"{f:.0f}"  # noqa: E731
    return f"bands {lo}-{hi - 1} ({fmt(hz[lo])}-{fmt(hz[hi])} Hz)"


def analyzer_run(engine, track):
    """The real analyzer over the track's levels: {feature name: per-frame array}. One LED frame per
    audio frame, because Show hands the analyzer's features to effects when it renders."""
    import native
    dt = float(np.median(np.diff(track["t"])))
    left = track["levels"][0].astype(np.float32) / 255.0
    right = track["levels"][1].astype(np.float32) / 255.0
    rows = np.empty((len(left), len(native.FEATURE_NAMES)), np.float32)
    for k in range(len(left)):
        engine.render(k * dt, dt, left[k], right[k], float(track["ref"][k]), 1.0)
        rows[k] = list(engine.features().values())
    return {name: rows[:, j] for j, name in enumerate(native.FEATURE_NAMES)}


def score_events(t_det, must, may):
    """(found, detections that count, delays) for a detector that outputs events."""
    if len(t_det) == 0:
        return 0, 0, np.zeros(0)
    found, counted = score_peaks(t_det, np.ones(len(t_det), np.float32), must, may, np.array([0.5]))
    j = np.searchsorted(must, t_det + MATCH_EARLY_S) - 1
    ok = (j >= 0) & (t_det - must[np.clip(j, 0, max(len(must) - 1, 0))] <= MATCH_LATE_S) if len(must) else np.zeros(len(t_det), bool)
    lags = t_det[ok] - must[j[ok]] if len(must) else np.zeros(0)
    # One event per hit is a find; a second one in the same window is a false detection.
    extra = int(ok.sum()) - int(found[0])
    return int(found[0]), int(counted[0]) + extra, lags


def cmd_report(args):
    import native
    tracks = load_tracks(args.only)
    paths = [TRACKS / f"{tr['id']}.npz" for tr in tracks]
    result = dict(created=datetime.datetime.now().isoformat(timespec="seconds"), tracks=len(tracks),
                  minutes=sum(tr["meta"]["duration"] for tr in tracks) / 60,
                  match_window_ms=[-1000 * MATCH_EARLY_S, 1000 * MATCH_LATE_S], analyzer={}, detectors={})
    print(f"{len(tracks)} tracks, {result['minutes']:.0f} min. A detection counts within "
          f"{-1000 * MATCH_EARLY_S:.0f}..+{1000 * MATCH_LATE_S:.0f} ms of a hit; hits under {MIN_STRENGTH:g} of a "
          f"track's typical strength are optional.")
    for c in ml.CLASSES:
        print(f"  {c:6s} {sum(len(targets(tr, c)[0]) for tr in tracks):7d} hits to find")

    # ---- the analyzer as it is
    native.remove_stale_builds()
    dll, warnings = native.build()
    if warnings:
        print("compiler warnings:\n" + warnings)
    engine = native.Engine(dll)
    try:
        engine.set_grid(layouts.grid_config(layouts.load(layouts.default_path())))
        engine.select_effect([n for n, _ in engine.effects()].index("Wiring test"))
        for item in args.analyzer or []:
            name, _, value = item.partition("=")
            print(f"analyzer {name.strip()} = {engine.set_analyzer_param(name.strip(), float(value)):g}")
        result["analyzer_tuning"] = {p["name"]: round(p["value"], 5) for p in engine.analyzer_params()}
        started = time.perf_counter()
        runs = [analyzer_run(engine, tr) for tr in tracks]
        print(f"\nTHE ANALYZER AS IT IS (lc::AudioAnalyzer on the levels tap; {time.perf_counter() - started:.0f} s)")
    finally:
        engine.close()
    print(f"{'output':10s} {'scored as':10s} {'F1':>5s} {'prec':>5s} {'recall':>6s} {'delay ms p50/p90':>17s}   "
          f"{'per-track F1 p10/p50/p90':>24s}   what else it fires on")
    for output in ("bass_hit", "kick_hit", "snare_hit", "hat_hit", "onset"):
        for c in ml.CLASSES:
            if output.endswith("_hit") and output != "bass_hit" and c != output[:-4]:
                continue
            found = counted = wanted = 0
            lags, per_track = [], []
            near = dict.fromkeys(ml.CLASSES, 0)
            false_total = 0
            for tr, run in zip(tracks, runs):
                t_det = tr["t"][run[output] > 0.5].astype(np.float64)
                must, may = targets(tr, c)
                f, n, lag = score_events(t_det, must, may)
                found, counted, wanted = found + f, counted + n, wanted + len(must)
                lags.append(lag)
                if len(must) >= 20:
                    per_track.append(f1_of(f, n, len(must))[0])
                # What the detections that missed this class were sitting on instead.
                miss = np.ones(len(t_det), bool)
                for times in (must, may):
                    if len(times):
                        j = np.clip(np.searchsorted(times, t_det + MATCH_EARLY_S) - 1, 0, len(times) - 1)
                        miss &= ~((t_det - times[j] <= MATCH_LATE_S) & (t_det - times[j] >= -MATCH_EARLY_S))
                false_total += int(miss.sum())
                for other in ml.CLASSES:
                    times = tr[f"{other}_t"]
                    if other != c and len(times) and miss.any():
                        j = np.clip(np.searchsorted(times, t_det[miss] + MATCH_EARLY_S) - 1, 0, len(times) - 1)
                        d = t_det[miss] - times[j]
                        near[other] += int(((d <= MATCH_LATE_S) & (d >= -MATCH_EARLY_S)).sum())
            f1, precision, recall = f1_of(found, counted, wanted)
            lags = np.concatenate(lags) if lags else np.zeros(0)
            pt = np.percentile(per_track, [10, 50, 90]) if per_track else [np.nan] * 3
            on = ", ".join(f"{o} {near[o] / max(false_total, 1):.0%}" for o in ml.CLASSES if o != c)
            delay = f"{1000 * np.percentile(lags, 50):5.0f} / {1000 * np.percentile(lags, 90):3.0f}" if len(lags) else "-"
            print(f"{output:10s} {c:10s} {f1:5.2f} {precision:5.2f} {recall:6.2f} {delay:>17s}   "
                  f"{pt[0]:7.2f} {pt[1]:5.2f} {pt[2]:5.2f}          false detections at: {on}")
            result["analyzer"][f"{output}/{c}"] = dict(f1=float(f1), precision=float(precision), recall=float(recall),
                                                       delay_ms_p50=float(1000 * np.percentile(lags, 50)) if len(lags) else None,
                                                       per_track_f1=[float(v) for v in pt])

    # ---- could tuning fix it? the analyzer's own continuous features, any threshold
    print("\nTHE ANALYZER'S FEATURES AT THEIR BEST THRESHOLD (what retuning alone could reach)")
    print(f"{'feature':12s} {'scored as':10s} {'F1':>5s} {'prec':>5s} {'recall':>6s} {'threshold':>9s}")
    grid = np.geomspace(0.002, 0.8, 64)
    for feature, c in (("bass_rise", "kick"), ("total_flux", "kick"), ("mid_rise", "snare"), ("total_flux", "snare"),
                       ("treble_rise", "hat"), ("total_flux", "hat")):
        found = np.zeros(len(grid), np.int64)
        counted = np.zeros(len(grid), np.int64)
        wanted = 0
        for tr, run in zip(tracks, runs):
            f = run[feature][:, None]
            idx = np.nonzero(peak_mask(f)[:, 0])[0]
            must, may = targets(tr, c)
            a, b = score_peaks(tr["t"][idx].astype(np.float64), f[idx, 0], must, may, grid)
            found, counted, wanted = found + a, counted + b, wanted + len(must)
        f1, precision, recall = f1_of(found, counted, wanted)
        k = int(np.argmax(f1))
        print(f"{feature:12s} {c:10s} {f1[k]:5.2f} {precision[k]:5.2f} {recall[k]:6.2f} {grid[k]:9.3f}")
        result["analyzer"][f"{feature}/{c}/best"] = dict(f1=float(f1[k]), precision=float(precision[k]),
                                                         recall=float(recall[k]), threshold=float(grid[k]))

    if args.analyzer_only:
        return finish_report(args, result, tracks, None)

    # ---- the best simple detector on each tap
    started = time.perf_counter()
    with multiprocessing.Pool(args.jobs) as pool:
        swept = pool.map(sweep_track, paths)
    print(f"\nTHE BEST SIMPLE DETECTOR ON EACH TAP (mean rise over k frames of a run of bands, one threshold for "
          f"every track; {time.perf_counter() - started:.0f} s)")
    print(f"{'class':6s} {'tap':9s} {'F1':>5s} {'prec':>5s} {'recall':>6s}  {'k':>1s} {'threshold':>9s}  "
          f"{'delay ms p50/p90':>17s}  {'per-track F1 p10/p50':>20s}  {'own thr p50':>11s}  bands")
    by_id = {tr["id"]: tr for tr in tracks}
    for c_index, c in enumerate(ml.CLASSES):
        for tap in THRESHOLDS:
            found = sum(s[1][tap][0][:, :, c_index] for s in swept).astype(np.float64)
            counted = sum(s[1][tap][1][:, :, c_index] for s in swept).astype(np.float64)
            wanted = sum(s[2][c_index] for s in swept)
            f1, precision, recall = f1_of(found, counted, wanted)
            a, b, k = np.unravel_index(int(np.argmax(f1)), f1.shape)
            bands = swept[0][1][tap][0].shape[1]
            nbands = 8 if tap.startswith("fast") else 32
            lo, hi = band_ranges(nbands)[b]
            assert bands == len(band_ranges(nbands))
            per_track, own_best, lags = [], [], []
            for tid, out, want in swept:
                if want[c_index] < 20:
                    continue
                tf, tn = out[tap][0][a, b, c_index].astype(float), out[tap][1][a, b, c_index].astype(float)
                track_f1 = f1_of(tf, tn, want[c_index])[0]
                per_track.append((track_f1[k], tid))
                own_best.append(track_f1.max())
                tr = by_id[tid]
                f = flux_features(tap_arrays(tr)[tap], FLUX_LAGS[a], [(lo, hi)])[:, 0]
                lags.append(first_crossings(tr["t"].astype(np.float64), f, THRESHOLDS[tap][k], targets(tr, c)[0]))
            lags = np.concatenate(lags) if lags else np.zeros(0)
            values = np.array([v for v, _ in per_track]) if per_track else np.array([np.nan])
            delay = f"{1000 * np.percentile(lags, 50):5.0f} / {1000 * np.percentile(lags, 90):3.0f}" if len(lags) else "-"
            print(f"{c:6s} {tap:9s} {f1[a, b, k]:5.2f} {precision[a, b, k]:5.2f} {recall[a, b, k]:6.2f}  {FLUX_LAGS[a]:1d} "
                  f"{THRESHOLDS[tap][k]:9.3f}  {delay:>17s}  {np.percentile(values, 10):9.2f} {np.percentile(values, 50):10.2f}  "
                  f"{np.median(own_best) if own_best else float('nan'):11.2f}  {describe_range(tap, lo, hi)}")
            worst = sorted(per_track)[:5]
            result["detectors"][f"{c}/{tap}"] = dict(
                f1=float(f1[a, b, k]), precision=float(precision[a, b, k]), recall=float(recall[a, b, k]),
                lag_frames=FLUX_LAGS[a], bands=[int(lo), int(hi)], threshold=float(THRESHOLDS[tap][k]),
                delay_ms_p50=float(1000 * np.percentile(lags, 50)) if len(lags) else None,
                per_track_f1_p10=float(np.percentile(values, 10)), per_track_f1_p50=float(np.percentile(values, 50)),
                own_threshold_f1_p50=float(np.median(own_best)) if own_best else None,
                worst_tracks=[dict(id=tid, f1=float(v)) for v, tid in worst])
        print()

    finish_report(args, result, tracks, swept)


def finish_report(args, result, tracks, swept):
    if args.compare:
        compare(result, args.compare)
    if args.save:
        RESULTS.mkdir(parents=True, exist_ok=True)
        if swept:
            for path in report_figures(tracks, swept, RESULTS / args.save):
                print(f"figure {path.relative_to(ROOT)}")
        out = RESULTS / f"{args.save}.json"
        out.write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(f"saved {out.relative_to(ROOT)}")


def report_figures(tracks, swept, folder):
    """signatures.png: the average of each tap around each kind of hit (what a detector has to go on).
    bands.png: how well a one-band detector does in each band (where each kind of hit shows)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    folder.mkdir(parents=True, exist_ok=True)
    before, after = 8, 24
    taps = ("levels", "raw dB")
    sums = {(c, tap): np.zeros((before + after, 32)) for c in ml.CLASSES for tap in taps}
    counts = dict.fromkeys(ml.CLASSES, 0)
    for tr in tracks:
        arrays = tap_arrays(tr)
        for c in ml.CLASSES:
            k = np.searchsorted(tr["t"], targets(tr, c)[0])
            k = k[(k >= before) & (k < len(tr["t"]) - after)]
            counts[c] += len(k)
            for tap in taps:
                x = arrays[tap]
                sums[c, tap] += np.sum([x[k + j] for j in range(-before, after)], axis=1)
    ms = (np.arange(-before, after + 1) - 0.5) * 1000.0 / (dsp.TEENSY_FS / dsp.TEENSY_HOP)
    fig, axes = plt.subplots(len(taps), len(ml.CLASSES), figsize=(17, 8), sharex=True, sharey=True)
    for col, c in enumerate(ml.CLASSES):
        for row, tap in enumerate(taps):
            mean = sums[c, tap] / max(counts[c], 1)
            mean = mean - mean[:before - 2].mean(axis=0)          # change from just before the hit
            limit = np.abs(mean).max() or 1.0
            ax = axes[row, col]
            mesh = ax.pcolormesh(ms, np.arange(33), mean.T, cmap="RdBu_r", vmin=-limit, vmax=limit, shading="flat")
            ax.axvline(0, color="k", lw=0.8)
            fig.colorbar(mesh, ax=ax, pad=0.01)
            ax.set_title(f"{c}: {tap} tap, {counts[c]} hits" + (" (0-1)" if tap == "levels" else " (dB)"))
            if col == 0:
                ax.set_ylabel("band")
            if row == len(taps) - 1:
                ax.set_xlabel("ms after the hit (frame arrival)")
    fig.suptitle("Average change in each band around a hit (frame 0 is the first frame that contains it)")
    fig.tight_layout()
    fig.savefig(folder / "signatures.png", dpi=80)
    plt.close(fig)

    fig, axes = plt.subplots(1, len(ml.CLASSES), figsize=(17, 4.2), sharey=True)
    hz = dsp.BandProcessor(44100).band_edges_hz
    for ax, (c_index, c) in zip(axes, enumerate(ml.CLASSES)):
        for tap in ("levels", "raw amp", "raw dB"):
            found = sum(s[1][tap][0][:, :32, c_index] for s in swept).astype(float)   # the 32 one-band detectors
            counted = sum(s[1][tap][1][:, :32, c_index] for s in swept).astype(float)
            f1 = f1_of(found, counted, sum(s[2][c_index] for s in swept))[0]
            ax.plot(np.arange(32), f1.max(axis=(0, 2)), label=tap)
        ax.set_title(f"{c}: best F1 of a one-band detector")
        ax.set_xticks(np.arange(0, 32, 4))
        ax.set_xticklabels([f"{b}\n{hz[b]:.0f} Hz" for b in range(0, 32, 4)], fontsize=8)
        ax.set_ylim(0, 1)
        ax.grid(alpha=0.3)
    axes[0].legend()
    fig.tight_layout()
    fig.savefig(folder / "bands.png", dpi=80)
    plt.close(fig)
    return [folder / "signatures.png", folder / "bands.png"]


def compare(result, name):
    path = RESULTS / f"{name}.json"
    if not path.exists():
        print(f"no saved result '{name}' to compare with")
        return
    old = json.loads(path.read_text(encoding="utf-8"))
    print(f"CHANGE vs {name} ({old['created']}, {old['tracks']} tracks)")
    changed = {k: (old.get("analyzer_tuning", {}).get(k), v) for k, v in result["analyzer_tuning"].items()
               if old.get("analyzer_tuning", {}).get(k) != v}
    if changed:
        print("  tuning: " + ", ".join(f"{k} {a} -> {b:g}" for k, (a, b) in changed.items()))
    for key, now in result["analyzer"].items():
        was = old["analyzer"].get(key)
        if was and abs(now["f1"] - was["f1"]) >= 0.005:
            print(f"  {key:24s} F1 {was['f1']:.2f} -> {now['f1']:.2f}  precision {was['precision']:.2f} -> "
                  f"{now['precision']:.2f}  recall {was['recall']:.2f} -> {now['recall']:.2f}")


# ------------------------------------------------------------------------------- plot and audition
def find_source(track, folders):
    for folder in folders:
        path = pathlib.Path(folder) / track["meta"]["file"]
        if path.exists():
            return path
    sys.exit(f"can't find {track['meta']['file']}; pass --music <folder>")


def cmd_plot(args):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import soundfile as sf
    from calibrate import parse_time
    colours = {"kick": "#ff4d4d", "snare": "#35c759", "hat": "#4da3ff", "bass": "#ffb000"}
    for track in load_tracks(args.track):
        start, seconds = parse_time(args.at), args.seconds
        source = find_source(track, args.music)
        fs = sf.info(str(source)).samplerate
        # Log bands no narrower than an FFT bin, so the low end has no empty rows.
        freqs = np.fft.rfftfreq(2048, 1.0 / fs)
        edges = freqs[np.unique(np.searchsorted(freqs, 30.0 * (16000.0 / 30.0) ** (np.arange(61) / 60)))]
        fig, axes = plt.subplots(4, 1, figsize=(18, 12), sharex=True, gridspec_kw=dict(height_ratios=[3, 3, 3, 1.4]))
        for ax, (title, path) in zip(axes, (("mix", source), ("drum stem", STEMS / track["id"] / "drums.flac"))):
            x, _ = sf.read(str(path), start=int(start * fs), frames=int(seconds * fs), dtype="float32", always_2d=True)
            power = ml.stft_bands(x.mean(axis=1), fs, edges, n_fft=2048)
            db = 10 * np.log10(power.T + 1e-12)
            t = start + np.arange(power.shape[0] + 1) * ml.HOP / fs
            ax.pcolormesh(t, np.arange(len(edges)), db, vmin=db.max() - 70, vmax=db.max(), cmap="magma", shading="flat")
            ticks = [50, 100, 200, 500, 1000, 2000, 5000, 10000]
            ax.set_yticks(np.interp(np.log(ticks), np.log(edges), np.arange(len(edges))))
            ax.set_yticklabels(ticks)
            ax.set_ylabel(f"{title} (Hz)")
        window = (track["t"] >= start) & (track["t"] <= start + seconds)
        levels = track["levels"].astype(np.float32).mean(axis=0)[window] / 255.0
        tt = track["t"][window]
        axes[2].pcolormesh(np.append(tt, tt[-1] + 0.0116) - 0.0116, np.arange(33), levels.T, vmin=0, vmax=1, cmap="magma", shading="flat")
        axes[2].set_ylabel("levels tap (band)\nwhat the analyzer sees")
        for row, c in enumerate(ml.CLASSES):
            t_ev, s_ev = track[f"{c}_t"], track[f"{c}_s"]
            keep = (t_ev >= start) & (t_ev <= start + seconds)
            for ax in axes[:3]:
                ax.vlines(t_ev[keep], *ax.get_ylim(), color=colours[c], lw=0.6, alpha=0.5)
            axes[3].vlines(t_ev[keep], row, row + np.clip(s_ev[keep], 0.15, 1.2) * 0.8, color=colours[c], lw=2)
        beats = track["beats"][(track["beats"] >= start) & (track["beats"] <= start + seconds)]
        axes[3].vlines(beats, -0.6, 0, color="0.4", lw=1)
        axes[3].set_yticks([-0.3, 0.4, 1.4, 2.4, 3.4])
        axes[3].set_yticklabels(["beats", *ml.CLASSES])
        axes[3].set_ylim(-0.7, 4.1)
        axes[3].set_xlim(start, start + seconds)
        axes[3].set_xlabel(f"{track['meta']['file']}  ({track['meta']['bpm']:.2f} BPM)   seconds")
        fig.tight_layout()
        out = pathlib.Path(args.out or LIBRARY / "plots") / f"{track['id'][:60]}_{int(start)}s.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out, dpi=80)
        plt.close(fig)
        print(out)


def cmd_audition(args):
    """The music with a sound on every label: a low thud on kicks, a noise burst on snares, a tick
    on hats, a beep on bass notes. Labels are right when the sounds land on the drums."""
    import soundfile as sf
    from calibrate import parse_time
    rng = np.random.default_rng(1)
    for track in load_tracks(args.track):
        start, seconds = parse_time(args.at), args.seconds
        source = find_source(track, args.music)
        fs = sf.info(str(source)).samplerate
        x, _ = sf.read(str(source), start=int(start * fs), frames=int(seconds * fs), dtype="float32", always_2d=True)
        x = 0.35 * x / (np.abs(x).max() + 1e-9)
        n = np.arange(int(0.05 * fs))
        decay = np.exp(-n / (0.008 * fs))
        sounds = {"kick": np.sin(2 * np.pi * 440 * n / fs) * decay, "snare": rng.normal(0, 0.5, len(n)) * decay,
                  "hat": np.sin(2 * np.pi * 6000 * n / fs) * np.exp(-n / (0.002 * fs)),
                  "bass": np.sin(2 * np.pi * 220 * n / fs) * decay}
        chosen = args.classes.split(",")
        for c in chosen:
            for t_ev in track[f"{c}_t"]:
                k = int(round((t_ev - start) * fs))
                if 0 <= k < len(x) - len(n):
                    x[k:k + len(n)] += 0.5 * sounds[c][:, None].astype(np.float32)
        out = pathlib.Path(args.out or LIBRARY / "audition") / f"{track['id'][:60]}_{int(start)}s_{'_'.join(chosen)}.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out), np.clip(x, -1, 1), fs)
        print(out)


# --------------------------------------------------------------------------------------- selftest
def synth_stems(fs=44100, bpm=128.0, bars=24, seed=5):
    """A generated tech-house loop as stems, with every hit's time known: kick on each beat with a
    click-less rumble thump a 16th later, clap on 2 and 4, off-beat hats, a bass note on each "&",
    a pad where vocals would be, and an 8-bar break (bars 8-15) before the kicks drop back in."""
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    n = int(fs * beat * 4 * bars) + fs
    stems = {k: np.zeros(n, np.float32) for k in ("drums", "bass", "vocals")}
    truth = {c: [] for c in ml.CLASSES}
    truth["thump"] = []

    def add(stem, at, sound, gain):
        k = int(round(at * fs))
        m = min(len(sound), n - k)
        stems[stem][k:k + m] += gain * sound[:m].astype(np.float32)
        return k / fs

    tt = np.arange(int(0.3 * fs)) / fs
    body = np.sin(2 * np.pi * np.cumsum(48 + 110 * np.exp(-tt * 40)) / fs) * np.exp(-tt * 10)
    click = rng.normal(0, 1, len(tt)) * np.exp(-tt * 400)
    kick = body + 0.5 * click
    thump = np.sin(2 * np.pi * 52 * tt) * np.exp(-tt * 14) * np.minimum(tt / 0.004, 1.0)
    clap = rng.normal(0, 1, len(tt)) * np.exp(-tt * 22)
    clap = np.convolve(clap, np.sin(2 * np.pi * 2200 * tt[:64]) * np.hanning(64), mode="same")   # a 2.2 kHz band of noise
    hat = np.diff(rng.normal(0, 1, len(tt) + 1)) * np.exp(-tt * 90)
    hat = np.convolve(hat, np.sin(2 * np.pi * 11000 * tt[:32]) * np.hanning(32), mode="same")
    note = np.sign(np.sin(2 * np.pi * 65 * tt)) * np.exp(-tt * 9) * np.minimum(tt / 0.002, 1.0)
    for b in range(4 * bars):
        at = 0.5 + b * beat
        in_break = 8 * 4 <= b < 16 * 4
        if not in_break:
            truth["kick"].append(add("drums", at, kick, 0.8))
            truth["thump"].append(add("drums", at + beat / 4, thump, 0.45))
            truth["bass"].append(add("bass", at + beat / 2, note, 0.35))
        if b % 2 == 1:
            truth["snare"].append(add("drums", at, clap / np.abs(clap).max(), 0.5))
        truth["hat"].append(add("drums", at + beat / 2, hat / np.abs(hat).max(), 0.3))
    t = np.arange(n) / fs
    stems["vocals"] += (0.05 * (np.sin(2 * np.pi * 330 * t) + np.sin(2 * np.pi * 440 * t))).astype(np.float32)
    mix = np.tanh(1.8 * sum(stems.values())) / np.tanh(1.8)
    return mix.astype(np.float32), stems, fs, {k: np.array(v) for k, v in truth.items()}, bpm


def cmd_selftest(args):
    mix, stems, fs, truth, bpm = synth_stems()
    labels = ml.label_track(mix, stems, fs)
    failures = []

    def check(label, ok, detail):
        print(f"  {'PASS' if ok else 'FAIL'}  {label}: {detail}")
        if not ok:
            failures.append(label)

    grid = labels["grid"]
    check("tempo", abs(grid["bpm"] - bpm) < 0.01, f"{grid['bpm']:.3f} (true {bpm:g})")
    beat_error = np.abs(truth["kick"][:, None] - grid["beats"][None, :]).min(axis=1)
    check("beats on the kicks", beat_error.max() < 0.006, f"worst {1000 * beat_error.max():.1f} ms")
    for c in ml.CLASSES:
        ev = labels["events"][c]
        strong = ev["t"][ev["strength"] >= MIN_STRENGTH]
        error = strong[:, None] - truth[c][None, :]
        nearest = error[np.arange(len(strong)), np.abs(error).argmin(axis=1)] if len(strong) else np.zeros(0)
        matched = int((np.abs(nearest) < 0.02).sum())
        check(f"{c} found", matched == len(truth[c]) and len(strong) == len(truth[c]),
              f"{matched}/{len(truth[c])} matched, {len(strong)} labelled")
        if matched:
            good = nearest[np.abs(nearest) < 0.02]
            check(f"{c} timing", abs(np.median(good)) < 0.0015 and np.abs(good).max() < 0.006,
                  f"median {1000 * np.median(good):+.1f} ms, worst {1000 * np.abs(good).max():.1f} ms "
                  f"(ONSET_BIAS_S['{c}'] = {ml.ONSET_BIAS_S[c]:g} already removed)")
    kick = labels["events"]["kick"]
    weak = kick["t"][kick["strength"] < MIN_STRENGTH]
    near_thump = (np.abs(weak[:, None] - truth["thump"][None, :]).min(axis=1) < 0.03) if len(weak) else np.zeros(0, bool)
    check("rumble thumps are weak kicks, not kicks", len(weak) > 0.9 * len(truth["thump"]) and near_thump.all(),
          f"{len(weak)} weak kicks for {len(truth['thump'])} thumps")
    drops = labels["sections"]["drops"]
    true_drop = truth["kick"][truth["kick"] > 0.5 + 60.0 / bpm * 60][0]
    check("the drop", len(drops) == 1 and abs(drops[0] - true_drop) < 0.02,
          f"{np.round(drops, 3)} (true {true_drop:.3f})")
    print("\n" + ("selftest passed" if not failures else "FAILED: " + ", ".join(failures)))
    return 1 if failures else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    jobs = max(1, min(8, (multiprocessing.cpu_count() or 2) - 2))
    p = sub.add_parser("scan", help="label every track that has stems and keep the Teensy's view of it")
    p.add_argument("inputs", nargs="+", help="folders or audio files")
    p.add_argument("--only", help="comma-separated track id patterns, e.g. 'mau_p*'")
    p.add_argument("--force", action="store_true", help="rescan tracks that are already cached")
    p.add_argument("--relabel", action="store_true", help="redo the labels of cached tracks, keeping the Teensy's view")
    p.add_argument("--jobs", type=int, default=jobs)
    p = sub.add_parser("library", help="what is in the music: tempo, sections, hits per beat, kick lift")
    p.add_argument("--only")
    p = sub.add_parser("report", help="score the analyzer and the best simple detectors against the labels")
    p.add_argument("--only")
    p.add_argument("--analyzer", action="append", metavar="NAME=VALUE", help="override an analyzer setting")
    p.add_argument("--analyzer-only", action="store_true", help="skip the detector sweep (a minute instead of several)")
    p.add_argument("--save", help="save as calibration/results/NAME.json")
    p.add_argument("--compare", help="compare with calibration/results/NAME.json")
    p.add_argument("--jobs", type=int, default=jobs)
    for name in ("plot", "audition"):
        p = sub.add_parser(name)
        p.add_argument("track", help="track id pattern, e.g. 'mau_p_neck*'")
        p.add_argument("--at", default="1:00", help="start, seconds or m:ss")
        p.add_argument("--seconds", type=float, default=8.0 if name == "plot" else 30.0)
        p.add_argument("--music", action="append", default=[str(pathlib.Path.home() / "Music" / "TestTracks")],
                       help="folder holding the audio files")
        p.add_argument("--out", help="output folder")
        if name == "audition":
            p.add_argument("--classes", default="kick,snare", help="which labels to sound")
    sub.add_parser("selftest", help="check the labeller on a generated track whose hits are known")
    args = ap.parse_args()
    commands = {"selftest": cmd_selftest, "scan": cmd_scan, "library": cmd_library, "report": cmd_report, "plot": cmd_plot,
                "audition": cmd_audition}
    return commands[args.command](args) or 0


if __name__ == "__main__":
    sys.exit(main())

"""Landmark audio fingerprints: can the ceiling tell which track is playing, from the FFT it already
computes, and how fast? Evaluated offline on the DJ's own library.

    python sim/fingerprint.py build "C:/Users/garre/Music/TestTracks"   # fingerprint every track (cached)
    python sim/fingerprint.py stats                                     # database size, BPM prior
    python sim/fingerprint.py eval --save lean                          # identification test
    python sim/fingerprint.py eval --profile dense --save dense
    python sim/fingerprint.py report lean --margin 3            # other decision settings, no rerun
    python sim/fingerprint.py position                                  # does the match give the place in the track?
    python sim/fingerprint.py tempo                                     # live BPM estimator accuracy

How it works (Wang 2003, the Shazam scheme):
- The spectrogram is the Teensy's: 2048-point Hann FFT every 512 samples (86 frames/s, 21.5 Hz bins),
  L and R power averaged, bins 43 Hz - 5 kHz, in dB.
- Peaks: a bin is a peak when it is the maximum of a (+-dt frames, +-df bins) rectangle and stands
  `prom_db` above the mean of its frame around it; the strongest `k` per frame are kept.
- Hashes: each peak (anchor) is paired with the next `fan` peaks 35-730 ms later and within `dfmax`
  bins: hash = (anchor bin, bin difference, frame difference), 21 bits. The database is every hash of
  every track with the track and the anchor's frame, sorted by hash.
- Query: the live hashes are looked up, each match votes for (track, offset between database and live
  time); a real match piles votes on one offset. A DJ's tempo change scales the frame differences (and,
  without key lock, the bins too), so the query is repeated under a set of speed hypotheses.
- Decision: the top (track, offset) score must reach a threshold that unknown tracks (held out of the
  database) never reach, and beat the runner-up track by a margin.

`eval` plays excerpts of the library as a DJ might: clean, +-8% speed with key lock (phase vocoder),
+8% without (resampled), bass cut, and blended with another track at equal level or 6 dB louder; it
reports how long identification takes, wrong identifications, and the false-positive rate on tracks
that are not in the database. Fingerprints live in calibration/library/fingerprints/ (git-ignored);
results in calibration/results/fingerprint_<name>.json.
"""

import argparse
import datetime
import json
import multiprocessing
import pathlib
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))

import dsp  # noqa: E402
from separate_stems import find_tracks, track_id  # noqa: E402

FP_DIR = ROOT / "calibration" / "library" / "fingerprints"
TRACKS = ROOT / "calibration" / "library" / "tracks"
RESULTS = ROOT / "calibration" / "results"

N, HOP = dsp.TEENSY_N, dsp.TEENSY_HOP
BIN_LO, BIN_HI = 2, 232            # 43 Hz .. 5 kHz of the 2048-point FFT
NBINS = BIN_HI - BIN_LO
FS_FILE = 44100                    # every track is brought to this rate; the Teensy's 44117.6 Hz differs by 0.04%
FPS = FS_FILE / HOP
OFF_FRAMES = 20                    # vote bin for the database-vs-live offset: 0.23 s
EXCERPT_S = 10.0
STEPS_S = np.arange(1.0, EXCERPT_S + 0.01, 0.5)

# Peak and hash settings: `lean` gives ~40 hashes/s, `dense` ~85/s (measured on the library).
PROFILES = {
    "lean": dict(dt=6, df=12, k=1, prom_db=8.0, fan=3, dtmin=3, dtmax=63, dfmax=60, qt=1, qf=1),
    "dense": dict(dt=6, df=12, k=2, prom_db=8.0, fan=4, dtmin=3, dtmax=63, dfmax=60, qt=1, qf=1),
}
CONDITIONS = ("clean", "stretch+8", "stretch-8", "stretch+4", "wsola+8", "wsola+4", "resample+8", "basscut",
              "blend0", "blend-6")
VARIANT_AXES = {"keylock": ("d",), "resample": ("d",)}   # hash fields that get +-tol in a query
MAX_BUCKET = 200                   # hashes this common in the database are dropped (stop words)
SIBLING_VOTES = 40                 # a clean excerpt scoring this on another track: same recording
HYPOTHESES = {
    "none": [(1.0, "keylock")],
    "stretch": [(1 + k / 100.0, "keylock") for k in range(-8, 9)],
    "both": [(1 + k / 100.0, "keylock") for k in range(-8, 9)]
            + [(1 + k / 100.0, "resample") for k in range(-8, 9) if k != 0],
}


# --------------------------------------------------------------------------------- fingerprinting
def spectrogram_db(stereo, chunk=2048):
    """(2, samples) float -> (frames, NBINS) float32 dB, the Teensy's FFT frames (L/R power averaged)."""
    count = (stereo.shape[1] - N) // HOP + 1
    win = np.hanning(N).astype(np.float32)
    scale = 1.0 / (0.09375 * N * N)   # full-scale sine = 0 dB, as in dsp.BandProcessor
    out = np.empty((max(count, 0), NBINS), np.float32)
    for s in range(0, count, chunk):
        e = min(count, s + chunk)
        idx = np.arange(N)[None, :] + HOP * np.arange(s, e)[:, None]
        fr = stereo[:, idx]
        fr = fr - fr.mean(axis=2, keepdims=True)
        p = np.abs(np.fft.rfft(fr * win, axis=2)[:, :, BIN_LO:BIN_HI]) ** 2
        out[s:e] = 10.0 * np.log10(np.maximum(p.mean(axis=0) * scale, 1e-12))
    return out


def local_max_mask(S, dt, df):
    nf, nb = S.shape
    T = S.copy()
    P = np.pad(S, ((dt, dt), (0, 0)), constant_values=-np.inf)
    for s in range(1, dt + 1):
        T = np.maximum(T, P[dt - s:dt - s + nf])
        T = np.maximum(T, P[dt + s:dt + s + nf])
    M = T.copy()
    Q = np.pad(T, ((0, 0), (df, df)), constant_values=-np.inf)
    for q in range(1, df + 1):
        M = np.maximum(M, Q[:, df - q:df - q + nb])
        M = np.maximum(M, Q[:, df + q:df + q + nb])
    return S >= M


def pick_peaks(S, dt, df, k, prom_db, floor_db=-75.0, **_):
    """-> (frames, k) int16 bin per slot, -1 = empty. Peaks are local maxima that stand prom_db above
    the frame's mean over +-3*df bins."""
    nf, nb = S.shape
    w = 3 * df
    P = np.pad(S, ((0, 0), (w, w)), mode="edge")
    cs = np.concatenate([np.zeros((nf, 1), np.float64), np.cumsum(P, axis=1, dtype=np.float64)], axis=1)
    local_mean = (cs[:, 2 * w + 1:] - cs[:, :-(2 * w + 1)]) / (2 * w + 1)
    ok = local_max_mask(S, dt, df) & (S - local_mean >= prom_db) & (S >= floor_db)
    cand = np.where(ok, S, -np.inf)
    idx = np.argpartition(-cand, k - 1, axis=1)[:, :k]
    vals = np.take_along_axis(cand, idx, 1)
    order = np.argsort(-vals, axis=1)
    idx, vals = np.take_along_axis(idx, order, 1), np.take_along_axis(vals, order, 1)
    return np.where(np.isfinite(vals), idx, -1).astype(np.int16)


def pack(f1, df, d, qf, qt):
    """Landmark -> 21-bit hash. f1: anchor bin (0..NBINS-1), df: bin difference, d: frame difference.
    Float inputs are rounded (queries under a speed hypothesis). Returns (hash uint32, valid)."""
    f1q = np.rint(np.asarray(f1, np.float64) / qf)
    dfq = np.rint(np.asarray(df, np.float64) / qf) + 64
    dq = np.rint(np.asarray(d, np.float64) / qt)
    valid = (f1q >= 0) & (f1q < 256) & (dfq >= 1) & (dfq < 128) & (dq >= 1) & (dq < 64)
    f1q, dfq, dq = (np.where(valid, a, 0).astype(np.uint32) for a in (f1q, dfq, dq))
    return (f1q << 13) | (dfq << 6) | dq, valid


def landmarks(slots, fan, dtmin, dtmax, dfmax, **_):
    """Pairs each peak with the next `fan` peaks in its target zone.
    -> frame (int32), f1, f2 (int16), d (int16) arrays, one row per landmark."""
    nf, K = slots.shape
    T, A, F1, F2, D = [], [], [], [], []
    for d in range(dtmin, min(dtmax, nf - 1) + 1):
        for a in range(K):
            f1 = slots[:nf - d, a]
            for b in range(K):
                f2 = slots[d:, b]
                m = (f1 >= 0) & (f2 >= 0) & (np.abs(f2.astype(np.int32) - f1) <= dfmax)
                t = np.nonzero(m)[0]
                T.append(t); A.append(t * K + a); F1.append(f1[m]); F2.append(f2[m])
                D.append(np.full(len(t), d, np.int16))
    if not T:
        z = np.zeros(0, np.int32)
        return z, z.astype(np.int16), z.astype(np.int16), z.astype(np.int16)
    T, A, F1, F2, D = (np.concatenate(x) for x in (T, A, F1, F2, D))
    order = np.lexsort((D, A))
    A = A[order]
    first = np.r_[True, A[1:] != A[:-1]]
    start = np.maximum.accumulate(np.where(first, np.arange(len(A)), 0))
    keep = (np.arange(len(A)) - start) < fan
    sel = order[keep]
    return T[sel].astype(np.int32), F1[sel], F2[sel], D[sel]


def fingerprint(stereo, prof):
    """Audio -> dict(frame, hash) plus counts. The database form of a track or of a live excerpt."""
    S = spectrogram_db(stereo)
    slots = pick_peaks(S, **prof)
    frame, f1, f2, d = landmarks(slots, **prof)
    h, valid = pack(f1, f2.astype(np.int32) - f1, d, prof["qf"], prof["qt"])
    return dict(frame=frame[valid], f1=f1[valid], df=(f2.astype(np.int32) - f1)[valid], d=d[valid],
                hash=h[valid], n_frames=S.shape[0], n_peaks=int((slots >= 0).sum()))


def load_audio(path):
    import soundfile as sf
    x, fs = sf.read(str(path), dtype="float32", always_2d=True)
    stereo = np.ascontiguousarray(x.T if x.shape[1] > 1 else np.repeat(x.T, 2, axis=0))[:2]
    if fs != FS_FILE:   # the Teensy hears everything at its own rate: fingerprints must be in its frames and bins
        t = np.arange(0, stereo.shape[1] - 1, fs / FS_FILE)
        stereo = np.stack([np.interp(t, np.arange(stereo.shape[1]), stereo[c]) for c in range(2)]).astype(np.float32)
        fs = FS_FILE
    return stereo, fs


def build_track(job):
    path, profile = job
    tid = track_id(path)
    out = FP_DIR / profile / f"{tid}.npz"
    if out.exists():
        return tid, "cached"
    stereo, fs = load_audio(path)
    fp = fingerprint(stereo, PROFILES[profile])
    meta = {}
    cache = TRACKS / f"{tid}.npz"
    if cache.exists():
        meta = json.loads(str(np.load(cache)["meta"]))
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, frame=fp["frame"], hash=fp["hash"], n_frames=fp["n_frames"], n_peaks=fp["n_peaks"],
                        seconds=stereo.shape[1] / fs, bpm=meta.get("bpm", 0.0), name=pathlib.Path(path).name)
    return tid, f"{fp['n_peaks'] / (fp['n_frames'] / FPS):.0f} peaks/s, {len(fp['hash']) / (fp['n_frames'] / FPS):.0f} hashes/s"


def cmd_build(args):
    paths = find_tracks(args.inputs)
    jobs = [(p, args.profile) for p in paths]
    started = time.perf_counter()
    with multiprocessing.Pool(args.jobs) as pool:
        for tid, msg in pool.imap_unordered(build_track, jobs):
            print(f"  {tid[:50]:50s} {msg}")
    print(f"{len(paths)} tracks, profile {args.profile}, {time.perf_counter() - started:.0f} s")


# --------------------------------------------------------------------------------------- database
class Database:
    """All hashes of a set of tracks sorted by hash, for numpy lookups."""

    def __init__(self, profile, exclude=(), max_bucket=MAX_BUCKET):
        self.profile = profile
        self.ids, keys, track, frame = [], [], [], []
        self.seconds, self.bpm = [], []
        for f in sorted((FP_DIR / profile).glob("*.npz")):
            tid = f.stem
            if tid in exclude:
                continue
            z = np.load(f)
            self.ids.append(tid)
            keys.append(z["hash"]); frame.append(z["frame"])
            track.append(np.full(len(z["hash"]), len(self.ids) - 1, np.uint16))
            self.seconds.append(float(z["seconds"])); self.bpm.append(float(z["bpm"]))
        keys = np.concatenate(keys); order = np.argsort(keys, kind="stable")
        self.keys = keys[order]
        self.track = np.concatenate(track)[order]
        self.frame = np.concatenate(frame)[order].astype(np.uint32)
        self.entries_total = len(self.keys)
        if max_bucket:
            uniq, first, cnt = np.unique(self.keys, return_index=True, return_counts=True)
            keep = np.ones(len(self.keys), bool)
            for f, c in zip(first[cnt > max_bucket], cnt[cnt > max_bucket]):
                keep[f:f + c] = False
            self.keys, self.track, self.frame = self.keys[keep], self.track[keep], self.frame[keep]

    def info(self):
        return dict(tracks=len(self.ids), minutes=round(sum(self.seconds) / 60, 1), hashes=self.entries_total,
                    hashes_kept=len(self.keys), hashes_per_s=round(self.entries_total / sum(self.seconds), 1),
                    bytes_8_per_entry=self.entries_total * 8)

    def lookup(self, q):
        """-> (index into keys/track/frame for every match, query index of each match)"""
        lo = np.searchsorted(self.keys, q, "left")
        hi = np.searchsorted(self.keys, q, "right")
        cnt = hi - lo
        total = int(cnt.sum())
        if total == 0:
            return np.zeros(0, np.int64), np.zeros(0, np.int64)
        starts = np.cumsum(cnt) - cnt
        idx = np.repeat(lo, cnt) + np.arange(total) - np.repeat(starts, cnt)
        return idx, np.repeat(np.arange(len(q)), cnt)


def query_variants(live, r, mode, tol):
    """The live landmarks transformed to the database's speed under one hypothesis, expanded to their
    neighbours: a speed change of r scales frame differences by r (and, without key lock, frequencies
    by 1/r), and rounding lands one off about half the time, so tol=1 also tries d+-1 (and f1+-1,
    df+-1 when resampled). -> list of (f1, df, d) arrays."""
    f1, df, d = live["f1"].astype(np.float64), live["df"].astype(np.float64), live["d"].astype(np.float64) * r
    if mode == "resample":       # played faster by r: every frequency is r times higher
        f1, df = (f1 + BIN_LO) / r - BIN_LO, df / r
    f1, df, d = np.rint(f1), np.rint(df), np.rint(d)   # nearest first, then the neighbours
    axes = VARIANT_AXES["resample" if (mode == "resample" and r != 1.0) else "keylock"]
    span = range(-tol, tol + 1)
    out = []
    for a in (span if "f1" in axes else (0,)):
        for b in (span if "df" in axes else (0,)):
            for c in (span if "d" in axes else (0,)):
                out.append((f1 + a, df + b, d + c))
    return out


def vote_table(db, live, hyps, prof, tol=1):
    """Every match of the live landmarks under every hypothesis as a vote for (track, offset), ready to
    be counted up to any point in the excerpt. -> dict."""
    keys, landmark, lookups = [], [], 0
    for r, mode in hyps:
        for f1, df, d in query_variants(live, r, mode, tol):
            h, valid = pack(f1, df, d, prof["qf"], prof["qt"])
            which = np.nonzero(valid)[0]
            q, tl = h[valid], live["frame"][valid]
            lookups += len(q)
            idx, qi = db.lookup(q)
            if len(idx) == 0:
                continue
            tr = db.track[idx].astype(np.int64)
            off = db.frame[idx].astype(np.float64) - tl[qi] * r
            for grid, shift in ((0, 0.0), (1, 0.5)):   # two offset grids: a match straddling a bin edge still piles up
                b = np.floor(off / OFF_FRAMES + shift).astype(np.int64) + (1 << 19)
                keys.append((grid << 40) | (tr << 20) | b)
                landmark.append(which[qi])
    if not keys:
        return dict(lookups=lookups, empty=True)
    keys, landmark = np.concatenate(keys), np.concatenate(landmark)
    # One live landmark may hit the same (track, offset) under neighbouring variants or hypotheses:
    # that is one vote. keys < 2^41 and landmark < 2^13 keep the product in int64.
    assert len(live["frame"]) < (1 << 13)
    ident = np.unique((keys << 13) | landmark)
    keys, times = ident >> 13, live["frame"][ident & 0x1FFF]
    uniq, inv = np.unique(keys, return_inverse=True)
    track_of = ((uniq >> 20) & 0xFFFFF).astype(np.int64)
    group_start = np.r_[0, np.nonzero(np.diff(track_of))[0] + 1]   # uniq is sorted: a track's bins are contiguous per grid
    order = np.argsort(times, kind="stable")
    return dict(lookups=lookups, empty=False, inv=inv[order], times=times[order], n_uniq=len(uniq),
                group_start=group_start, group_track=track_of[group_start])


def scores_at(table, T, n_tracks):
    """Best (track, offset) score of every track from the votes of the first T seconds."""
    per_track = np.zeros(n_tracks)
    if table["empty"]:
        return per_track
    n = int(np.searchsorted(table["times"], T * FPS, "right"))
    counts = np.bincount(table["inv"][:n], minlength=table["n_uniq"])
    np.maximum.at(per_track, table["group_track"], np.maximum.reduceat(counts, table["group_start"]))
    return per_track


def match_steps(db, live, hyps, prof, steps_s=STEPS_S, tol=1):
    """Votes for a live excerpt under each hypothesis, scored after each of `steps_s` seconds of it.
    -> (best track index, best score, runner-up track's score) per step, and the lookup count."""
    table = vote_table(db, live, hyps, prof, tol)
    n_tracks = len(db.ids)
    out = np.zeros((len(steps_s), 3))
    for i, T in enumerate(steps_s):
        per_track = scores_at(table, T, n_tracks)
        best = int(np.argmax(per_track))
        second = np.max(np.delete(per_track, best)) if n_tracks > 1 else 0.0
        out[i] = best, per_track[best], second
    return out, table["lookups"]


# ------------------------------------------------------------------------------- DJ manipulations
def stretch_keylock(x, r, n=2048, hs=512):
    """Phase vocoder: play (2, L) audio at speed r with the pitch unchanged."""
    ha = hs * r
    L = x.shape[1]
    nfr = int((L - n) / ha)
    pos = np.floor(np.arange(nfr) * ha).astype(np.int64)
    win = np.hanning(n).astype(np.float32)
    frames = x[:, pos[:, None] + np.arange(n)[None, :]] * win
    X = np.fft.rfft(frames, axis=2)
    mag, ph = np.abs(X), np.angle(X)
    omega = 2 * np.pi * np.arange(n // 2 + 1) / n
    dpos = np.diff(pos).astype(np.float64)
    dphi = ph[:, 1:] - ph[:, :-1] - omega[None, None, :] * dpos[None, :, None]
    dphi = (dphi + np.pi) % (2 * np.pi) - np.pi
    adv = (omega[None, None, :] * dpos[None, :, None] + dphi) / dpos[None, :, None] * hs
    phase = np.concatenate([ph[:, :1], ph[:, :1] + np.cumsum(adv, axis=1)], axis=1)
    y = np.fft.irfft(mag * np.exp(1j * phase), n=n, axis=2) * win
    out = np.zeros((2, (nfr - 1) * hs + n), np.float64)
    norm = np.zeros(out.shape[1], np.float64)
    for k in range(nfr):
        out[:, k * hs:k * hs + n] += y[:, k]
        norm[k * hs:k * hs + n] += win ** 2
    return (out / np.maximum(norm, 1e-3)).astype(np.float32)


def stretch_wsola(x, r, win=2048, hop=512, search=384, step=8):
    """WSOLA: play (2, L) audio at speed r with the pitch unchanged, by overlap-adding grains taken
    from the input at r times the output rate, each shifted (within +-search samples) to line up with
    the natural continuation of the previous grain. Time-domain, so transients and spectral peaks
    stay intact, unlike the phase vocoder; DJ software sits somewhere between the two."""
    L = x.shape[1]
    w = np.hanning(win)
    mono = x.mean(axis=0)
    n_out = int((L - win - 2 * search) / (hop * r))
    out = np.zeros((2, (n_out - 1) * hop + win))
    norm = np.zeros(out.shape[1])
    deltas = np.arange(-search, search + 1, step)
    pos = search
    for k in range(n_out):
        nominal = int(k * hop * r) + search
        if k > 0:
            target = mono[pos + hop:pos + hop + win]
            cands = mono[(nominal + deltas)[:, None] + np.arange(win)[None, :]]
            pos = nominal + int(deltas[np.argmax(cands @ target)])
        else:
            pos = nominal
        out[:, k * hop:k * hop + win] += x[:, pos:pos + win] * w
        norm[k * hop:k * hop + win] += w
    return (out / np.maximum(norm, 1e-3)).astype(np.float32)


def resample(x, r):
    """Play (2, L) audio at speed r, pitch following (a turntable)."""
    L = x.shape[1]
    t = np.arange(0, L - 1, r)
    return np.stack([np.interp(t, np.arange(L), x[c]) for c in range(2)]).astype(np.float32)


def basscut(x, fs, f_lo=150.0, f_hi=250.0):
    X = np.fft.rfft(x, axis=1)
    f = np.fft.rfftfreq(x.shape[1], 1.0 / fs)
    g = np.clip((f - f_lo) / (f_hi - f_lo), 0.0, 1.0)
    return np.fft.irfft(X * g, n=x.shape[1], axis=1).astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-9)


def make_excerpt(stereo, fs, start_s, condition, other=None):
    n = int(EXCERPT_S * fs) + N
    s0 = int(start_s * fs)
    if condition == "clean":
        return stereo[:, s0:s0 + n]
    if condition.startswith("stretch"):
        r = 1 + int(condition[7:]) / 100.0
        return stretch_keylock(stereo[:, s0:s0 + int(n * r) + N], r)[:, :n]
    if condition.startswith("wsola"):
        r = 1 + int(condition[5:]) / 100.0
        return stretch_wsola(stereo[:, s0:s0 + int(n * r) + 2 * N], r)[:, :n]
    if condition.startswith("resample"):
        r = 1 + int(condition[8:]) / 100.0
        return resample(stereo[:, s0:s0 + int(n * r) + 2], r)[:, :n]
    if condition == "basscut":
        return basscut(stereo[:, s0:s0 + n], fs)
    if condition.startswith("blend"):
        gain_db = float(condition[5:] or 0)       # this track relative to the other
        a = stereo[:, s0:s0 + n]
        b = other[:, :n]
        return a + b * (rms(a) / rms(b)) * 10 ** (-gain_db / 20.0)
    raise ValueError(condition)


_DB = None
_DB_KEY = None


def worker_db(profile, exclude):
    global _DB, _DB_KEY
    if _DB_KEY != (profile, exclude):
        _DB = Database(profile, exclude=exclude)
        _DB_KEY = (profile, exclude)
    return _DB


def sibling_probe(job):
    """Three clean excerpts of one track against the whole library: which other tracks score high."""
    path, profile = job
    db = worker_db(profile, ())
    prof = PROFILES[profile]
    tid = track_id(path)
    stereo, fs = load_audio(path)
    dur = stereo.shape[1] / fs
    me = db.ids.index(tid)
    found = {}
    for frac in (0.3, 0.5, 0.7):
        live = fingerprint(make_excerpt(stereo, fs, frac * dur, "clean"), prof)
        table = vote_table(db, live, HYPOTHESES["none"], prof)
        scores = scores_at(table, EXCERPT_S, len(db.ids))
        scores[me] = 0
        for j in np.nonzero(scores >= SIBLING_VOTES)[0]:
            found[db.ids[j]] = max(found.get(db.ids[j], 0), float(scores[j]))
    return tid, found


def find_siblings(profile, paths, jobs):
    """Tracks that are the same recording (an original and an extended mix, a duplicate file), found
    by the matcher itself. -> {track id: set of sibling ids}; cached per profile."""
    cache = FP_DIR / profile / "siblings.json"
    if cache.exists():
        return {k: set(v) for k, v in json.loads(cache.read_text()).items()}
    print("finding duplicate recordings in the library ...")
    sib = {track_id(p): set() for p in paths}
    with multiprocessing.Pool(jobs) as pool:
        for tid, found in pool.imap_unordered(sibling_probe, [(p, profile) for p in paths]):
            for other, score in found.items():
                sib[tid].add(other); sib.setdefault(other, set()).add(tid)
                print(f"  {tid[:40]} ~ {other[:40]} ({score:.0f} votes)")
    cache.write_text(json.dumps({k: sorted(v) for k, v in sib.items()}, indent=1))
    return sib


def eval_track(job):
    """One track's excerpts under every condition, matched against the database."""
    path, profile, hyp_names, conditions, starts, other_path, other_start, db_exclude, accept = job
    db = worker_db(profile, db_exclude)
    prof = PROFILES[profile]
    tid = track_id(path)
    stereo, fs = load_audio(path)
    other = None
    if any(c.startswith("blend") for c in conditions):
        o, _ = load_audio(other_path)
        other = o[:, int(other_start * fs):int(other_start * fs) + int(EXCERPT_S * fs) + N]
    truth = db.ids.index(tid) if tid in db.ids else -1
    accept_idx = sorted(db.ids.index(a) for a in accept if a in db.ids)
    other_idx = db.ids.index(track_id(other_path)) if other_path and track_id(other_path) in db.ids else -1
    results = []
    timing = 0.0
    for start_s in starts:
        for cond in conditions:
            ex = make_excerpt(stereo, fs, start_s, cond, other)
            live = fingerprint(ex, prof)
            for hn in hyp_names:
                t0 = time.perf_counter()
                steps, lookups = match_steps(db, live, HYPOTHESES[hn], prof)
                timing += time.perf_counter() - t0
                results.append(dict(track=tid, start=start_s, cond=cond, hyp=hn, truth=truth, accept=accept_idx,
                                    other=other_idx, n_hashes=int(len(live["hash"])), lookups=lookups,
                                    steps=steps.tolist()))
    return tid, results, timing


def cmd_eval(args):
    paths = find_tracks(args.inputs)
    ids = [track_id(p) for p in paths]
    siblings = find_siblings(args.profile, paths, args.jobs)
    rng = np.random.default_rng(args.seed)
    holdout = set()
    for tid in rng.permutation(ids).tolist():        # hold out whole sibling groups
        if len(holdout) >= args.holdout:
            break
        holdout |= {tid} | siblings.get(tid, set())
    holdout = sorted(holdout)
    known = [p for p in paths if track_id(p) not in holdout]
    db = Database(args.profile, exclude=tuple(holdout))
    print(f"database: {len(db.ids)} tracks, {db.entries_total:,} hashes ({len(db.keys):,} after the stop-word cap), "
          f"{sum(db.seconds) / 60:.0f} min; held out: {len(holdout)}; sibling pairs: "
          f"{sum(len(v) for v in siblings.values()) // 2}")
    conditions = args.conditions.split(",")
    hyps = args.hypotheses.split(",")
    jobs = []
    for p in paths:
        tid = track_id(p)
        n_ex = args.unknown_excerpts if tid in holdout else args.excerpts
        dur = float(np.load(FP_DIR / args.profile / f"{tid}.npz")["seconds"])
        starts = sorted(rng.uniform(15.0, dur - EXCERPT_S * 1.1 - 15.0, size=n_ex).round(1).tolist())
        other = known[int(rng.integers(len(known)))]
        while track_id(other) == tid or track_id(other) in siblings.get(tid, ()):
            other = known[int(rng.integers(len(known)))]
        odur = float(np.load(FP_DIR / args.profile / f"{track_id(other)}.npz")["seconds"])
        conds = conditions if tid not in holdout else [c for c in conditions if not c.startswith("blend")] or ["clean"]
        accept = sorted({tid} | siblings.get(tid, set()))
        jobs.append((p, args.profile, hyps, conds, starts, other, float(rng.uniform(15.0, odur - 30.0)),
                     tuple(holdout), accept))
    started = time.perf_counter()
    rows, match_time = [], 0.0
    with multiprocessing.Pool(args.jobs) as pool:
        for i, (tid, res, tm) in enumerate(pool.imap_unordered(eval_track, jobs)):
            rows += res; match_time += tm
            print(f"\r  {i + 1}/{len(jobs)} tracks", end="", flush=True)
    print(f"\n{len(rows)} queries in {time.perf_counter() - started:.0f} s "
          f"(matching alone {match_time:.0f} s of CPU, {1e3 * match_time / len(rows):.1f} ms per query)")
    dump = dict(profile=args.profile, database=db.info(), hyps=hyps, conditions=conditions, holdout=holdout,
                ms_per_query=1e3 * match_time / len(rows), rows=rows)
    if args.save:
        out = FP_DIR / args.profile / f"rows_{args.save}.json"
        out.write_text(json.dumps(dump))
        print(f"raw rows: {out.relative_to(ROOT)} (re-summarize with `report {args.save} --profile {args.profile}`)")
    report(dump, args)


def cmd_report(args):
    dump = json.loads((FP_DIR / args.profile / f"rows_{args.name}.json").read_text())
    report(dump, args)


def report(dump, args):
    summary = summarize(dump, args)
    print_summary(summary)
    if args.save:
        RESULTS.mkdir(exist_ok=True)
        out = RESULTS / f"fingerprint_{args.save}.json"
        out.write_text(json.dumps(summary, indent=1))
        print(f"saved {out.relative_to(ROOT)}")


def summarize(dump, args):
    rows, hyps, conditions = dump["rows"], dump["hyps"], dump["conditions"]
    steps = STEPS_S.tolist()
    summary = dict(date=datetime.datetime.now().isoformat(timespec="seconds"), profile=dump["profile"],
                   settings=PROFILES[dump["profile"]], excerpt_s=EXCERPT_S, steps_s=steps, margin=args.margin,
                   max_bucket=MAX_BUCKET, database=dump["database"], ms_per_query=round(dump["ms_per_query"], 1),
                   hypotheses={h: len(HYPOTHESES[h]) for h in hyps}, results={})
    for hn in hyps:
        unk = [r for r in rows if r["hyp"] == hn and r["truth"] < 0]
        # Threshold: unknown tracks must (almost) never fire. Take the peak score each unknown excerpt
        # reaches over its 10 s and sit one vote above the args.fp_quantile of that distribution.
        peaks = np.array([max(s[1] for s in r["steps"]) for r in unk]) if unk else np.array([0.0])
        thr = float(np.quantile(peaks, args.fp_quantile)) + 1.0 if unk else args.min_score
        thr = max(thr, args.min_score)
        fp = float(np.mean(peaks >= thr)) if unk else None
        per_cond = {}
        for cond in conditions:
            sel = [r for r in rows if r["hyp"] == hn and r["cond"] == cond and r["truth"] >= 0]
            if not sel:
                continue
            tt, found_other, wrong, never = [], 0, 0, 0
            for r in sel:
                fired = None
                for T, (best, score, second) in zip(steps, r["steps"]):
                    if score >= thr and score >= args.margin * max(second, 1.0):
                        fired = (T, int(best))
                        break
                if fired is None:
                    never += 1
                elif fired[1] in r["accept"]:
                    tt.append(fired[0])
                elif fired[1] == r["other"]:
                    found_other += 1
                else:
                    wrong += 1
            tt = np.array(tt)
            per_cond[cond] = dict(n=len(sel), identified=len(tt), found_other=found_other, wrong=wrong,
                                  not_identified=never, by_3s=int((tt <= 3.0).sum()), by_5s=int((tt <= 5.0).sum()),
                                  median_s=float(np.median(tt)) if len(tt) else None,
                                  p90_s=float(np.quantile(tt, 0.9)) if len(tt) else None,
                                  lookups_per_s=round(float(np.mean([r["lookups"] for r in sel])) / EXCERPT_S),
                                  live_hashes_per_s=round(float(np.mean([r["n_hashes"] for r in sel])) / EXCERPT_S, 1))
        summary["results"][hn] = dict(threshold=thr, unknown_excerpts=len(unk), false_positive_rate=fp,
                                      unknown_peak_scores=dict(median=float(np.median(peaks)),
                                                               p90=float(np.quantile(peaks, 0.9)), max=float(peaks.max())),
                                      conditions=per_cond)
    return summary


def print_summary(s):
    d = s["database"]
    print(f"\nprofile {s['profile']}: {d['hashes_per_s']} hashes/s -> {d['hashes'] / 1e6:.2f} M entries, "
          f"{d['bytes_8_per_entry'] / 1e6:.1f} MB for {d['minutes']:.0f} min of music; "
          f"matching {s['ms_per_query']:.0f} ms per 10 s query (all hypothesis sets, this PC)")
    for hn, r in s["results"].items():
        u = r["unknown_peak_scores"]
        print(f"\nhypotheses '{hn}' ({s['hypotheses'][hn]}): threshold {r['threshold']:.0f} votes, margin x{s['margin']} "
              f"(unknown tracks peak at median {u['median']:.0f}, p90 {u['p90']:.0f}, max {u['max']:.0f}; "
              f"false positives {100 * (r['false_positive_rate'] or 0):.1f}% of {r['unknown_excerpts']})")
        print(f"  {'condition':12s} {'n':>4s} {'found':>6s} {'other':>5s} {'wrong':>5s} {'miss':>5s} {'<=3s':>5s} "
              f"{'<=5s':>5s} {'median':>7s} {'p90':>6s} {'lookups/s':>10s}")
        for cond, c in r["conditions"].items():
            med = f"{c['median_s']:.1f}" if c["median_s"] else "-"
            p90 = f"{c['p90_s']:.1f}" if c["p90_s"] else "-"
            print(f"  {cond:12s} {c['n']:4d} {c['identified']:6d} {c['found_other']:5d} {c['wrong']:5d} "
                  f"{c['not_identified']:5d} {c['by_3s']:5d} {c['by_5s']:5d} {med:>7s} {p90:>6s} {c['lookups_per_s']:10d}")


# --------------------------------------------------------------------------------------- position
def locate(db, live, hyps, prof, upto_s=EXCERPT_S):
    """Where in which track: the winning (track, offset) pile from the first upto_s seconds, with the
    offset refined to the median of its votes. -> dict(track, speed, position_s at live time 0, votes,
    runner_up = best other offset of the same track / votes), or None."""
    keep = live["frame"] <= upto_s * FPS
    sub = {k: v[keep] for k, v in live.items() if isinstance(v, np.ndarray)}
    best = None
    for r, mode in hyps:
        offs, trs, lms = [], [], []
        for f1, df, d in query_variants(sub, r, mode, 1):
            h, valid = pack(f1, df, d, prof["qf"], prof["qt"])
            which = np.nonzero(valid)[0]
            idx, qi = db.lookup(h[valid])
            if len(idx):
                offs.append(db.frame[idx].astype(np.float64) - sub["frame"][valid][qi] * r)
                trs.append(db.track[idx].astype(np.int64)); lms.append(which[qi])
        if not offs:
            continue
        offs, trs, lms = np.concatenate(offs), np.concatenate(trs), np.concatenate(lms)
        for shift in (0.0, 0.5):
            key = (trs << 24) | (np.floor(offs / OFF_FRAMES + shift).astype(np.int64) + (1 << 20))
            ident, first = np.unique((key << 13) | lms, return_index=True)   # one vote per landmark
            piles, votes = np.unique(ident >> 13, return_counts=True)
            j = int(np.argmax(votes))
            if best is None or votes[j] > best["votes"]:
                track = int(piles[j] >> 24)
                # neighbouring bins of the winner hold its spill-over, not another position
                far = votes[((piles >> 24) == track) & (np.abs((piles & 0xFFFFFF) - (piles[j] & 0xFFFFFF)) > 2)]
                best = dict(track=track, speed=r, votes=int(votes[j]),
                            position_s=float(np.median(offs[first[(ident >> 13) == piles[j]]])) / FPS,
                            runner_up=float(far.max()) / float(votes[j]) if len(far) else 0.0)
    return best


def position_track(job):
    path, profile, starts = job
    db = worker_db(profile, ())
    prof = PROFILES[profile]
    tid = track_id(path)
    truth = db.ids.index(tid)
    stereo, fs = load_audio(path)
    cache = TRACKS / f"{tid}.npz"
    bpm = json.loads(str(np.load(cache)["meta"]))["bpm"] if cache.exists() else 0.0
    rows = []
    for start in starts:
        for cond, hn, thr in (("clean", "none", 45), ("wsola+6", "stretch", 76)):
            live = fingerprint(make_excerpt(stereo, fs, start, cond), prof)
            true_pos = start + (384 / fs if cond != "clean" else 0.0)   # WSOLA's first grain starts `search` samples in
            for upto in (3.0, 10.0):
                got = locate(db, live, HYPOTHESES[hn], prof, upto)
                ok = got is not None and got["track"] == truth and got["votes"] >= thr
                rows.append(dict(cond=cond, upto=upto, ok=ok, bpm=bpm,
                                 err=got["position_s"] - true_pos if ok else None,
                                 speed=got["speed"] if ok else None, runner_up=got["runner_up"] if ok else None))
    return rows


def cmd_position(args):
    paths = find_tracks(args.inputs)
    rng = np.random.default_rng(args.seed)
    jobs = []
    for p in paths:
        dur = float(np.load(FP_DIR / args.profile / f"{track_id(p)}.npz")["seconds"])
        jobs.append((p, args.profile, rng.uniform(20.0, dur - 40.0, args.excerpts).round(2).tolist()))
    with multiprocessing.Pool(args.jobs) as pool:
        rows = [r for res in pool.imap_unordered(position_track, jobs) for r in res]
    print(f"position of the winning pile, {len(paths)} tracks x {args.excerpts} excerpts (thresholds as in eval):")
    for cond in ("clean", "wsola+6"):
        for upto in (3.0, 10.0):
            sel = [r for r in rows if r["cond"] == cond and r["upto"] == upto]
            ok = [r for r in sel if r["ok"]]
            err = np.array([r["err"] for r in ok])
            good = np.abs(err) < 0.25
            print(f"  {cond:8s} first {upto:2.0f} s: identified {len(ok)}/{len(sel)}, right position {good.sum()}/{len(ok)} "
                  f"(|error| median {1e3 * np.median(np.abs(err[good])):.0f} ms, p95 {1e3 * np.quantile(np.abs(err[good]), 0.95):.0f} ms, "
                  f"max {1e3 * np.abs(err[good]).max():.0f} ms)")
            bad = [r for r in ok if abs(r["err"]) >= 0.25]
            if bad:
                bars = np.array([r["err"] * r["bpm"] / 240.0 for r in bad])
                whole = np.abs(bars - np.rint(bars)) < 0.05
                print(f"           wrong position {len(bad)}: {whole.sum()} by a whole number of bars "
                      f"({sorted(np.rint(bars[whole]).astype(int).tolist())}), {len(bad) - whole.sum()} other "
                      f"({np.round(bars[~whole], 2).tolist()} bars)")
            ru = np.array([r["runner_up"] for r in ok])
            print(f"           another position of the same track scores {100 * np.median(ru):.0f}% of the winner (median); "
                  f"over 80% in {int((ru > 0.8).sum())} excerpts; wrong positions have {np.round([r['runner_up'] for r in bad], 2).tolist()}")


# ------------------------------------------------------------------------------------------ stats
def cmd_stats(args):
    db = Database(args.profile)
    entries = len(db.keys)
    minutes = sum(db.seconds) / 60
    uniq, counts = np.unique(db.keys, return_counts=True)
    print(f"profile {args.profile}: {len(db.ids)} tracks, {minutes:.0f} min")
    print(f"  {entries:,} hashes = {entries / (minutes * 60):.0f}/s, {entries * 8 / 1e6:.1f} MB at 8 B/entry, "
          f"{entries * 5 / 1e6:.1f} MB at 5 B (21-bit hash + 7-bit track + 12-bit frame/8)")
    print(f"  {len(uniq):,} distinct of {1 << 21:,} possible hashes; a random lookup returns "
          f"{(counts ** 2).sum() / entries:.1f} entries on average (weighted), busiest {counts.max()}")
    per_1000 = entries / len(db.ids) * 1000
    print(f"  per track: {entries / len(db.ids):,.0f} entries, {entries / len(db.ids) * 8 / 1e3:.0f} kB; "
          f"a 1000-track library: {per_1000 * 8 / 1e6:.0f} MB")
    bpm = np.array(db.bpm)
    print(f"\nBPM prior (library BPM {bpm.min():.0f}-{bpm.max():.0f}, median {np.median(bpm):.0f}):")
    sizes = np.array([len(db.keys[db.track == i]) for i in range(len(db.ids))], np.float64)
    for tol in (0.04, 0.08, 0.12):
        keep = [sizes[np.abs(bpm - b) <= tol * b].sum() / entries for b in bpm]
        print(f"  live BPM +-{100 * tol:.0f}% keeps {100 * np.median(keep):.0f}% of the database "
              f"(median over tracks; range {100 * min(keep):.0f}-{100 * max(keep):.0f}%)")


# ------------------------------------------------------------------------------------------ tempo
def estimate_bpm(flux, lo_bpm=70.0, hi_bpm=180.0):
    """Autocorrelation tempo estimate of a flux envelope (FPS frames/s)."""
    x = flux - flux.mean()
    energy = max(float(np.dot(x, x)), 1e-9)
    lags = np.arange(int(FPS * 60 / hi_bpm), int(FPS * 60 / lo_bpm) + 1)
    ac = np.array([np.dot(x[:-l], x[l:]) for l in lags]) / energy
    score = ac.copy()
    for i, l in enumerate(lags):    # reward the double lag agreeing (a beat every lag and every 2 lags)
        l2 = 2 * l
        if l2 < len(x):
            score[i] += 0.5 * np.dot(x[:-l2], x[l2:]) / energy
    i = int(np.argmax(score))
    frac = 0.0
    if 0 < i < len(lags) - 1:      # parabolic interpolation
        y0, y1, y2 = score[i - 1], score[i], score[i + 1]
        denom = y0 - 2 * y1 + y2
        frac = 0.5 * (y0 - y2) / denom if abs(denom) > 1e-12 else 0.0
    return 60.0 * FPS / (lags[i] + frac)


def cmd_tempo(args):
    from music_profile import from_db_u8
    win = int(args.window * FPS)
    hits, octave, total, errs = 0, 0, 0, []
    files = sorted(TRACKS.glob("*.npz"))
    for f in files:
        z = np.load(f)
        meta = json.loads(str(z["meta"]))
        true = meta["bpm"]
        raw = from_db_u8(z["raw"])
        flux = np.maximum(np.diff(raw, axis=0), 0).sum(axis=1)
        for s in range(int(15 * FPS), len(flux) - win - int(15 * FPS), int(args.hop * FPS)):
            est = estimate_bpm(flux[s:s + win])
            total += 1
            rel = est / true
            if abs(rel - 1) <= 0.02:
                hits += 1; errs.append(100 * (rel - 1))
            elif abs(rel - 2) <= 0.04 or abs(rel - 0.5) <= 0.01:
                octave += 1
    print(f"tempo estimator, {args.window:.0f} s windows, {total} windows over {len(files)} tracks:")
    print(f"  within 2% of the labelled BPM: {100 * hits / total:.1f}%   octave error: {100 * octave / total:.1f}%   "
          f"other: {100 * (total - hits - octave) / total:.1f}%")
    if errs:
        print(f"  error when right: mean {np.mean(errs):+.2f}%, sd {np.std(errs):.2f}%")


# ------------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="fingerprint every track in the folders (cached per profile)")
    b.add_argument("inputs", nargs="+")
    b.add_argument("--profile", default="lean", choices=PROFILES)
    b.add_argument("--jobs", type=int, default=8)
    s = sub.add_parser("stats", help="database size and what a BPM prior would keep")
    s.add_argument("--profile", default="lean", choices=PROFILES)
    e = sub.add_parser("eval", help="identification test with DJ-style manipulations")
    e.add_argument("inputs", nargs="*", default=["C:/Users/garre/Music/TestTracks"])
    e.add_argument("--profile", default="lean", choices=PROFILES)
    e.add_argument("--hypotheses", default="none,stretch,both")
    e.add_argument("--conditions", default=",".join(CONDITIONS))
    e.add_argument("--excerpts", type=int, default=4, help="excerpts per known track")
    e.add_argument("--unknown-excerpts", type=int, default=12, help="excerpts per held-out track")
    e.add_argument("--holdout", type=int, default=10, help="tracks kept out of the database")
    e.add_argument("--seed", type=int, default=1)
    e.add_argument("--jobs", type=int, default=8)
    e.add_argument("--save")
    po = sub.add_parser("position", help="how well the match gives the position in the track")
    po.add_argument("inputs", nargs="*", default=["C:/Users/garre/Music/TestTracks"])
    po.add_argument("--profile", default="lean", choices=PROFILES)
    po.add_argument("--excerpts", type=int, default=3)
    po.add_argument("--seed", type=int, default=7)
    po.add_argument("--jobs", type=int, default=8)
    r = sub.add_parser("report", help="re-summarize a saved eval with other decision settings")
    r.add_argument("name")
    for q in (e, r):
        q.add_argument("--margin", type=float, default=2.0, help="best score must be this times the runner-up")
        q.add_argument("--min-score", type=float, default=8.0)
        q.add_argument("--fp-quantile", type=float, default=1.0, help="threshold sits above this quantile of unknown peaks")
    r.add_argument("--profile", default="lean", choices=PROFILES)
    r.add_argument("--save")
    t = sub.add_parser("tempo", help="autocorrelation BPM estimator against the labelled BPM")
    t.add_argument("--window", type=float, default=8.0)
    t.add_argument("--hop", type=float, default=10.0)
    args = ap.parse_args()
    {"build": cmd_build, "stats": cmd_stats, "eval": cmd_eval, "report": cmd_report, "position": cmd_position,
     "tempo": cmd_tempo}[args.cmd](args)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()

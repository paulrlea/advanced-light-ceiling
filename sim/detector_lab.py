"""Can a small learned classifier find the drums better than a threshold on a band rise?

Trains per-class frame classifiers on the library music_profile.py scanned, and scores them with
the same rules as its report (same match window, same optional hits, one threshold for every
track), so the F1 here reads directly against `calibration/results/tech_house_baseline.md`.

    .venv-labels/Scripts/python.exe sim/detector_lab.py                       # the standard comparison
    .venv-labels/Scripts/python.exe sim/detector_lab.py --classes snare --look 2,4,6 --models gbt
    .venv-labels/Scripts/python.exe sim/detector_lab.py --only "mau_p*,josh_baker*" --folds 2   # quick check

Needs scikit-learn, which lives in .venv-labels with the other heavy packages.

What keeps the numbers honest:
- **Scored out of fold, split by artist.** Every track is scored by a model that never saw it or
  anything else by its first-named artist (the same producer's kick sample isn't a fair test, and
  the library has a few duplicate files).
- **Causal features.** A model at frame t sees frames up to t only. `look` is how many frames after
  the hit's first frame it waits before deciding: each is 11.6 ms of extra delay.
- **The same inputs a Teensy detector would have:** the `levels` tap (what the analyzer gets today)
  or the `raw amp` tap (band powers before smoothing); see music_profile.py.

Features per frame (FEATURES below): each band now, its change over 1, 2, 4 and 8 frames, the mean
rise of a few runs of bands, and each range's level against its own ~1 s average.
"""

import argparse
import json
import pathlib
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))

import music_labels as ml  # noqa: E402
import music_profile as mp  # noqa: E402

LAGS = (1, 2, 4, 8)
RUNS = ((0, 3), (3, 5), (0, 8), (8, 16), (16, 24), (18, 26), (24, 32), (27, 31), (0, 32))
SLOW_S = 1.0
THRESHOLDS = np.linspace(0.02, 0.98, 49)
NEGATIVE_SHARE = 0.4      # of the frames with no hit, the share used for training


def features(track, tap, extra=False):
    """(frames, features) float32, causal."""
    x = mp.tap_arrays(track)[tap]
    cols = [x]
    rises = {}
    for lag in LAGS:
        d = np.zeros_like(x)
        d[lag:] = x[lag:] - x[:-lag]
        cols.append(d)
        rises[lag] = np.maximum(d, 0.0)
    for lo, hi in RUNS:
        for lag in LAGS[:3]:
            cols.append(rises[lag][:, lo:hi].mean(axis=1, keepdims=True))
    a = 1.0 - np.exp(-1.0 / (SLOW_S * 86.13))
    groups = np.stack([x[:, lo:hi].mean(axis=1) for lo, hi in RUNS], axis=1)
    slow = np.empty_like(groups)
    acc = groups[0].copy()
    for k in range(len(groups)):
        acc += (groups[k] - acc) * a
        slow[k] = acc
    cols += [groups - slow, slow]
    if extra:
        # How many of the bands from 800 Hz up rise together: a clap or a hat is noise and lifts
        # them all, a voice or a synth lifts a few harmonics.
        for lag in (2, 4):
            scale = rises[lag][:, 16:].mean() + 1e-9
            cols.append((rises[lag][:, 16:] > scale).mean(axis=1, keepdims=True))
            cols.append(rises[lag][:, 16:].min(axis=1, keepdims=True))
        # Left against right (levels tap only): claps and hats are wide, kicks, bass and lead vocals
        # sit in the middle.
        if tap == "levels":
            side = np.abs(track["levels"][0].astype(np.float32) - track["levels"][1].astype(np.float32)) / 255.0
            side_groups = np.stack([side[:, lo:hi].mean(axis=1) for lo, hi in RUNS], axis=1)
            cols.append(side_groups)
            for lag in (2, 4):
                d = np.zeros_like(side_groups)
                d[lag:] = side_groups[lag:] - side_groups[:-lag]
                cols.append(d)
    return np.concatenate(cols, axis=1).astype(np.float32)


def targets(track, name, look):
    """(y, use): y marks the frame `look` after each required hit's first frame; `use` drops the
    frames either side of it and around optional hits, where the right answer is a matter of taste."""
    t = track["t"]
    must, may = mp.targets(track, name)
    y = np.zeros(len(t), bool)
    use = np.ones(len(t), bool)
    for times, positive in ((may, False), (must, True)):
        k = np.searchsorted(t, times) + look
        k = k[k < len(t) - 1]
        for d in (-1, 0, 1):
            use[np.clip(k + d, 0, len(t) - 1)] = False
        if positive:
            y[k] = True
            use[k] = True
    return y, use


def artist(track_id):
    return "_".join(track_id.split("_")[:2])


def make_model(kind):
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.tree import DecisionTreeClassifier
    if kind == "tree":
        return DecisionTreeClassifier(max_depth=8, min_samples_leaf=50, class_weight="balanced", random_state=1)
    if kind == "forest":
        return RandomForestClassifier(n_estimators=30, max_depth=10, min_samples_leaf=20, class_weight="balanced",
                                      n_jobs=-1, random_state=1)
    if kind == "gbt":
        return HistGradientBoostingClassifier(max_iter=150, max_leaf_nodes=31, learning_rate=0.1, random_state=1)
    raise ValueError(kind)


def model_size(model):
    """(trees, decision nodes) of a fitted model: what would have to fit in the Teensy's flash."""
    if hasattr(model, "tree_"):
        return 1, int((model.tree_.children_left >= 0).sum())
    if hasattr(model, "estimators_"):
        return len(model.estimators_), int(sum((e.tree_.children_left >= 0).sum() for e in model.estimators_))
    trees = [p for stage in model._predictors for p in stage]
    return len(trees), int(sum((p.nodes["is_leaf"] == 0).sum() for p in trees))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="comma-separated track id patterns")
    ap.add_argument("--classes", default="kick,snare,hat")
    ap.add_argument("--taps", default="levels", help="comma-separated 32-band taps: levels, raw amp, raw dB")
    ap.add_argument("--extra", action="store_true", help="add the noisiness and left/right features")
    ap.add_argument("--models", default="tree,forest,gbt")
    ap.add_argument("--look", default="2", help="comma-separated frames of delay to try")
    ap.add_argument("--folds", type=int, default=4)
    ap.add_argument("--save", help="save as calibration/results/NAME.json")
    args = ap.parse_args()

    tracks = mp.load_tracks(args.only)
    artists = sorted({artist(tr["id"]) for tr in tracks})
    rng = np.random.default_rng(7)
    fold_of = dict(zip(artists, rng.permutation(len(artists)) % args.folds))
    folds = np.array([fold_of[artist(tr["id"])] for tr in tracks])
    print(f"{len(tracks)} tracks by {len(artists)} artists in {args.folds} folds "
          f"({', '.join(str(int((folds == f).sum())) for f in range(args.folds))} tracks)")
    result = dict(tracks=len(tracks), folds=args.folds, rows=[])

    print(f"\n{'class':6s} {'tap':8s} {'model':7s} {'look':>4s} {'F1':>5s} {'prec':>5s} {'recall':>6s} {'thr':>5s} "
          f"{'delay ms p50/p90':>17s}  {'per-track F1 p10/p50':>20s}  {'trees':>5s} {'nodes':>7s}  {'fit s':>5s}")
    for tap in [s.strip() for s in args.taps.split(",")]:
        started = time.perf_counter()
        feats = [features(tr, tap, args.extra) for tr in tracks]
        print(f"# {tap}: {feats[0].shape[1]} features per frame, {sum(len(f) for f in feats)} frames "
              f"({time.perf_counter() - started:.0f} s)", flush=True)
        for name in args.classes.split(","):
            for look in [int(v) for v in args.look.split(",")]:
                labels = [targets(tr, name, look) for tr in tracks]
                for kind in args.models.split(","):
                    started = time.perf_counter()
                    probs = [None] * len(tracks)
                    size = (0, 0)
                    for fold in range(args.folds):
                        train = [i for i in range(len(tracks)) if folds[i] != fold]
                        rows_x, rows_y = [], []
                        for i in train:
                            y, use = labels[i]
                            keep = use & (y | (rng.random(len(y)) < NEGATIVE_SHARE))
                            rows_x.append(feats[i][keep])
                            rows_y.append(y[keep])
                        model = make_model(kind).fit(np.concatenate(rows_x), np.concatenate(rows_y))
                        size = model_size(model)
                        for i in np.nonzero(folds == fold)[0]:
                            probs[i] = model.predict_proba(feats[i])[:, 1].astype(np.float32)
                    found = np.zeros(len(THRESHOLDS))
                    counted = np.zeros(len(THRESHOLDS))
                    wanted = 0
                    per_track = []
                    for tr, p in zip(tracks, probs):
                        idx = np.nonzero(mp.peak_mask(p[:, None])[:, 0])[0]
                        must, may = mp.targets(tr, name)
                        a, b = mp.score_peaks(tr["t"][idx].astype(np.float64), p[idx], must, may, THRESHOLDS)
                        found, counted, wanted = found + a, counted + b, wanted + len(must)
                        per_track.append((a, b, len(must)))
                    f1, precision, recall = mp.f1_of(found, counted, wanted)
                    k = int(np.argmax(f1))
                    track_f1 = [mp.f1_of(a[k], b[k], n)[0] for a, b, n in per_track if n >= 20]
                    lags = np.concatenate([mp.first_crossings(tr["t"].astype(np.float64), p, THRESHOLDS[k], mp.targets(tr, name)[0])
                                           for tr, p in zip(tracks, probs)])
                    print(f"{name:6s} {tap:8s} {kind:7s} {look:4d} {f1[k]:5.2f} {precision[k]:5.2f} {recall[k]:6.2f} "
                          f"{THRESHOLDS[k]:5.2f} {1000 * np.percentile(lags, 50):9.0f} / {1000 * np.percentile(lags, 90):3.0f}  "
                          f"{np.percentile(track_f1, 10):9.2f} {np.percentile(track_f1, 50):10.2f}  "
                          f"{size[0]:5d} {size[1]:7d}  {time.perf_counter() - started:5.0f}", flush=True)
                    result["rows"].append(dict(cls=name, tap=tap, model=kind, look=look, f1=float(f1[k]),
                                               precision=float(precision[k]), recall=float(recall[k]),
                                               threshold=float(THRESHOLDS[k]),
                                               delay_ms_p50=float(1000 * np.percentile(lags, 50)),
                                               per_track_f1_p10=float(np.percentile(track_f1, 10)),
                                               per_track_f1_p50=float(np.percentile(track_f1, 50)),
                                               trees=size[0], nodes=size[1]))
    if args.save:
        out = mp.RESULTS / f"{args.save}.json"
        out.write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(f"\nsaved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

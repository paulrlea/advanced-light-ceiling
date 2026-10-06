"""How good could drum detection get with a neural network, and how big does it have to be?

The boosted trees in the analyzer (detector_lab.py) see 32 band levels. This trains small causal
conv nets on a fuller view of the same audio (80 mel bands at two window lengths) and scores them
with the same rules, folds and thresholds, so the numbers read straight against
`calibration/results/classifier_trees.md`. Three questions:

  ceiling   what does a large model reach when it may look 200 ms past the hit (`--looks 18`)? That is
            as close as a model can get to the labels themselves, which come from separated stems.
  size      how does accuracy fall as the model shrinks towards what a Teensy could run?
  input     is it the model or the input? (`--input bands` feeds the same nets the 32 levels.)

    .venv-labels/Scripts/python.exe sim/ceiling_lab.py mels                       # once: mel cache (GPU, ~4 min)
    .venv-labels/Scripts/python.exe sim/ceiling_lab.py train --widths 8,16,32,64 --looks 2,4,18 --save ceiling
    .venv-labels/Scripts/python.exe sim/ceiling_lab.py train --input bands --widths 32 --looks 2,4 --save ceiling_bands
    .venv-labels/Scripts/python.exe sim/ceiling_lab.py train --only "mau_p*,josh_baker*" --folds 2 --widths 8 --steps 300   # smoke test

What keeps the numbers honest (as in detector_lab.py):
- Scored out of fold, split by first-named artist, with the same fold assignment.
- Causal: every convolution pads on the past side only, so the output at frame t has seen frames up
  to t. `look` frames of delay (11.6 ms each) are given by training the output at t to report a hit
  that started at t - look. With look > 6 the detection would fall outside the scoring window, so
  those runs are scored shifted back by `look`: they are offline references, not detectors.
- A fixed number of training steps per model, no early stopping on the test folds.

Model: input (channels, frames, bins) -> three 3x3 conv blocks of width W, 2W, 4W, each halving the
bins -> 1x1 to 8W -> four dilated (1, 2, 4, 8) residual 1-D convs over time -> kick, snare, hat.
It sees 36 frames (420 ms) of history. `MACs/frame` is the multiply-accumulates for one new frame
when run as a streaming filter, the number to compare against a processor's budget.
"""

import argparse
import json
import pathlib
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))

import detector_lab as lab  # noqa: E402
import music_profile as mp  # noqa: E402

MELS = ROOT / "calibration" / "library" / "mels"
FS, HOP, N_LONG, N_SHORT, N_MELS = 44100, 512, 2048, 512, 80
CLASSES = ("kick", "snare", "hat")
HISTORY = 40            # frames of context a crop is given before its loss counts (the net sees 36)
CROP = 256
POS_WEIGHT = 4.0
OFFLINE_LOOK = 6        # looks beyond this are scored shifted back: outside the +100 ms match window
AMP = False            # mixed precision: no faster on a GTX 1650 (and channels_last is 6x slower there); --amp for newer GPUs


# ------------------------------------------------------------------------------------------- mels
def mel_filterbank(n_fft, n_mels=N_MELS, fmin=40.0, fmax=16000.0):
    mel = lambda f: 2595.0 * np.log10(1.0 + f / 700.0)
    inv = lambda m: 700.0 * (10.0 ** (m / 2595.0) - 1.0)
    pts = inv(np.linspace(mel(fmin), mel(fmax), n_mels + 2))
    freqs = np.arange(n_fft // 2 + 1) * FS / n_fft
    fb = np.zeros((n_mels, len(freqs)), np.float32)
    for m in range(n_mels):
        lo, c, hi = pts[m:m + 3]
        fb[m] = np.maximum(0.0, np.minimum((freqs - lo) / (c - lo), (hi - freqs) / (hi - c)))
        if fb[m].sum() <= 0:                       # narrower than a bin (short window, low bands): nearest bin
            fb[m, int(np.argmin(np.abs(freqs - c)))] = 1.0
        fb[m] /= fb[m].sum()
    return fb


def cmd_mels(args):
    import soundfile as sf
    import torch
    import torchaudio
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    fbs = {n: torch.from_numpy(mel_filterbank(n)).to(dev) for n in (N_LONG, N_SHORT)}
    wins = {n: torch.hann_window(n, periodic=False, device=dev) for n in (N_LONG, N_SHORT)}
    MELS.mkdir(parents=True, exist_ok=True)
    tracks = mp.load_tracks(args.only)
    started = time.perf_counter()
    for i, tr in enumerate(tracks):
        out = MELS / f"{tr['id']}.npy"
        if out.exists() and not args.force:
            continue
        path = pathlib.Path(args.folder) / tr["meta"]["file"]
        x, fs = sf.read(str(path), dtype="float32", always_2d=True)
        x = torch.from_numpy(np.ascontiguousarray(x.T[:2])).to(dev)
        if x.shape[0] == 1:
            x = x.repeat(2, 1)
        if fs != FS:
            x = torchaudio.functional.resample(x, fs, FS)
        chans = []
        for n in (N_LONG, N_SHORT):
            # frame k covers samples [k*HOP, k*HOP + N_LONG); the short window is the end of it
            seg = x if n == N_LONG else x[:, N_LONG - N_SHORT:]
            spec = torch.stft(seg, n, hop_length=HOP, win_length=n, window=wins[n], center=False, return_complex=True)
            power = (spec.abs() ** 2).mean(dim=0) / (0.09375 * n * n)          # L/R power averaged; full-scale sine = 0 dB
            chans.append(10.0 * torch.log10(fbs[n] @ power + 1e-10).T)          # (frames, mels)
        frames = min(c.shape[0] for c in chans)
        m = torch.stack([c[:frames] for c in chans], dim=0).half().cpu().numpy()   # (2, frames, mels)
        np.save(out, m)
        print(f"\r  {i + 1}/{len(tracks)} {tr['id'][:50]:50s} {m.shape[1]} frames", end="", flush=True)
    print(f"\nmel cache in {MELS.relative_to(ROOT)} ({time.perf_counter() - started:.0f} s)")


def frame_times(frames):
    """When the Teensy could first know about frame k: the time its last sample arrives."""
    return (np.arange(frames) * HOP + N_LONG) / FS


# ------------------------------------------------------------------------------------------ model
def build_model(width, in_ch, bins):
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    class Causal2d(nn.Module):
        def __init__(self, cin, cout):
            super().__init__()
            self.conv = nn.Conv2d(cin, cout, 3, padding=(0, 1), bias=False)
            self.bn = nn.BatchNorm2d(cout)

        def forward(self, x):                                  # (B, C, T, F)
            x = F.relu(self.bn(self.conv(F.pad(x, (0, 0, 2, 0)))))
            return F.max_pool2d(x, (1, 2))

    class Causal1d(nn.Module):
        def __init__(self, ch, dilation):
            super().__init__()
            self.pad = 2 * dilation
            self.conv = nn.Conv1d(ch, ch, 3, dilation=dilation, bias=False)
            self.bn = nn.BatchNorm1d(ch)

        def forward(self, x):                                  # (B, C, T)
            return x + F.relu(self.bn(self.conv(F.pad(x, (self.pad, 0)))))

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            w = width
            self.front = nn.Sequential(Causal2d(in_ch, w), Causal2d(w, 2 * w), Causal2d(2 * w, 4 * w))
            self.bins_out = bins // 8
            self.proj = nn.Conv1d(4 * w * self.bins_out, 8 * w, 1, bias=False)
            self.proj_bn = nn.BatchNorm1d(8 * w)
            self.time = nn.Sequential(*[Causal1d(8 * w, d) for d in (1, 2, 4, 8)])
            self.head = nn.Conv1d(8 * w, len(CLASSES), 1)

        def forward(self, x):                                  # (B, C, T, F) -> (B, classes, T)
            x = self.front(x)
            b, c, t, f = x.shape
            x = x.permute(0, 1, 3, 2).reshape(b, c * f, t)
            x = F.relu(self.proj_bn(self.proj(x)))
            return self.head(self.time(x))

    return Net()


def macs_per_frame(model, in_ch, bins):
    """Multiply-accumulates for one new frame of a streaming implementation."""
    import torch.nn as nn
    total, f = 0, bins
    for m in model.modules():
        if isinstance(m, nn.Conv2d):
            total += m.weight.numel() * f          # every output bin of the new frame
            f //= 2
        elif isinstance(m, nn.Conv1d):
            total += m.weight.numel()
    return total


# ------------------------------------------------------------------------------------------- data
def load_inputs(tracks, kind):
    """-> per track: x (C, T, F) float16 array, t (T,) frame times."""
    xs, ts = [], []
    for tr in tracks:
        if kind == "mel":
            path = MELS / f"{tr['id']}.npy"
            if not path.exists():
                sys.exit(f"no mel cache for {tr['id']} (run `ceiling_lab.py mels` first)")
            x = np.load(path)
            x = ((x.astype(np.float32) + 50.0) / 25.0).astype(np.float16)      # dB -> roughly unit scale
            t = frame_times(x.shape[1])
        else:
            x = (tr["levels"].astype(np.float32).mean(axis=0) / 255.0)[None].astype(np.float16)   # (1, T, 32)
            t = tr["t"].astype(np.float64)
        xs.append(x); ts.append(t)
    return xs, ts


def make_targets(tr, t, look):
    """(T, classes) y and use masks, by detector_lab's rule on this input's own frame times."""
    view = dict(tr, t=t)
    y = np.zeros((len(t), len(CLASSES)), np.float32)
    use = np.zeros((len(t), len(CLASSES)), np.float32)
    for c, name in enumerate(CLASSES):
        yc, uc = lab.targets(view, name, look)
        y[:, c], use[:, c] = yc, uc
    return y, use


# --------------------------------------------------------------------------------------- training
def train_fold(xs, ys, uses, train_idx, width, steps, batch, dev, seed):
    import torch
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    in_ch, bins = xs[0].shape[0], xs[0].shape[2]
    model = build_model(width, in_ch, bins).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-3, total_steps=steps, pct_start=0.15)
    scaler = torch.amp.GradScaler(enabled=AMP)
    pos_weight = torch.full((len(CLASSES), 1), POS_WEIGHT, device=dev)
    lengths = np.array([xs[i].shape[1] for i in train_idx], np.float64)
    span = HISTORY + CROP
    model.train()
    for step in range(steps):
        picks = rng.choice(len(train_idx), size=batch, p=lengths / lengths.sum())
        xb, yb, ub = [], [], []
        for p in picks:
            i = train_idx[p]
            s = int(rng.integers(0, xs[i].shape[1] - span))
            xb.append(xs[i][:, s:s + span]); yb.append(ys[i][s:s + span]); ub.append(uses[i][s:s + span])
        x = torch.stack(xb).float()
        x = x + (torch.rand(batch, 1, 1, 1, device=dev) - 0.5) * (0.5 if in_ch == 2 else 0.0)   # +-6 dB gain (mel only)
        y = torch.stack(yb).permute(0, 2, 1)
        u = torch.stack(ub).permute(0, 2, 1).clone()
        u[:, :, :HISTORY] = 0
        with torch.autocast(dev.type, dtype=torch.float16, enabled=AMP):
            logits = model(x)
        loss = torch.nn.functional.binary_cross_entropy_with_logits(logits.float(), y, weight=u, pos_weight=pos_weight,
                                                                    reduction="sum") / u.sum().clamp(min=1)
        opt.zero_grad(set_to_none=True)
        scaler.scale(loss).backward()
        scaler.step(opt); scaler.update(); sched.step()
    return model


def predict(model, x, dev, chunk=4096):
    import torch
    model.eval()
    out = np.zeros((x.shape[1], len(CLASSES)), np.float32)
    with torch.no_grad(), torch.autocast(dev.type, dtype=torch.float16, enabled=AMP):
        for s in range(0, x.shape[1], chunk):
            a = max(0, s - HISTORY)
            logits = model(x[None, :, a:s + chunk].float())
            out[s:s + chunk] = torch.sigmoid(logits[0, :, s - a:].float()).T.cpu().numpy()
    return out


def score(tracks, ts, probs, c, name, look):
    """detector_lab's scoring of one class. Offline looks are shifted back so the peak sits on the hit."""
    shift = look if look > OFFLINE_LOOK else 0
    found = np.zeros(len(lab.THRESHOLDS)); counted = np.zeros(len(lab.THRESHOLDS)); wanted = 0
    per_track, series = [], []
    for tr, t, p in zip(tracks, ts, probs):
        f = p[:, c]
        if shift:
            f = np.concatenate([f[shift:], np.zeros(shift, np.float32)])
        series.append(f)
        idx = np.nonzero(mp.peak_mask(f[:, None])[:, 0])[0]
        must, may = mp.targets(tr, name)
        a, b = mp.score_peaks(t[idx], f[idx], must, may, lab.THRESHOLDS)
        found, counted, wanted = found + a, counted + b, wanted + len(must)
        per_track.append((a, b, len(must)))
    f1, precision, recall = mp.f1_of(found, counted, wanted)
    k = int(np.argmax(f1))
    track_f1 = [mp.f1_of(a[k], b[k], n)[0] for a, b, n in per_track if n >= 20]
    lags = np.concatenate([mp.first_crossings(t, f, lab.THRESHOLDS[k], mp.targets(tr, name)[0])
                           for tr, t, f in zip(tracks, ts, series)])
    return dict(f1=float(f1[k]), precision=float(precision[k]), recall=float(recall[k]), threshold=float(lab.THRESHOLDS[k]),
                delay_ms_p50=float(1000 * np.percentile(lags, 50)), delay_ms_p90=float(1000 * np.percentile(lags, 90)),
                per_track_f1_p10=float(np.percentile(track_f1, 10)), per_track_f1_p50=float(np.percentile(track_f1, 50)),
                offline=bool(shift))


def cmd_train(args):
    import torch
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tracks = mp.load_tracks(args.only)
    artists = sorted({lab.artist(tr["id"]) for tr in tracks})
    rng = np.random.default_rng(7)                       # detector_lab's fold assignment
    fold_of = dict(zip(artists, rng.permutation(len(artists)) % args.folds))
    folds = np.array([fold_of[lab.artist(tr["id"])] for tr in tracks])
    xs_np, ts = load_inputs(tracks, args.input)
    xs = [torch.from_numpy(x).to(dev) for x in xs_np]
    in_ch, bins = xs_np[0].shape[0], xs_np[0].shape[2]
    frames = sum(x.shape[1] for x in xs_np)
    print(f"{len(tracks)} tracks by {len(artists)} artists in {args.folds} folds, {frames:,} frames, input {args.input} "
          f"({in_ch} x {bins}), {dev}")
    result = dict(tracks=len(tracks), folds=args.folds, input=args.input, steps=args.steps, rows=[])
    print(f"\n{'width':>5s} {'MACs/frame':>11s} {'params':>8s} {'look':>4s} {'class':6s} {'F1':>5s} {'prec':>5s} {'recall':>6s} "
          f"{'delay ms p50/p90':>17s}  {'per-track F1 p10/p50':>20s}  {'train s':>7s}")
    for width in [int(v) for v in args.widths.split(",")]:
        probe = build_model(width, in_ch, bins)
        macs, params = macs_per_frame(probe, in_ch, bins), sum(p.numel() for p in probe.parameters())
        batch = args.batch if width <= 32 else max(8, args.batch // (width // 32 * 2))
        for look in [int(v) for v in args.looks.split(",")]:
            started = time.perf_counter()
            targets = [make_targets(tr, t, look) for tr, t in zip(tracks, ts)]
            ys = [torch.from_numpy(y).to(dev) for y, _ in targets]
            uses = [torch.from_numpy(u).to(dev) for _, u in targets]
            probs = [None] * len(tracks)
            for fold in range(args.folds):
                train_idx = [i for i in range(len(tracks)) if folds[i] != fold]
                model = train_fold(xs, ys, uses, train_idx, width, args.steps, batch, dev, seed=100 + fold)
                for i in np.nonzero(folds == fold)[0]:
                    probs[i] = predict(model, xs[i], dev)
                del model
            took = time.perf_counter() - started
            for c, name in enumerate(CLASSES):
                s = score(tracks, ts, probs, c, name, look)
                tag = "*" if s["offline"] else " "
                print(f"{width:5d} {macs:11,d} {params:8,d} {look:3d}{tag} {name:6s} {s['f1']:5.2f} {s['precision']:5.2f} "
                      f"{s['recall']:6.2f} {s['delay_ms_p50']:9.0f} / {s['delay_ms_p90']:3.0f}  "
                      f"{s['per_track_f1_p10']:9.2f} {s['per_track_f1_p50']:10.2f}  {took:7.0f}", flush=True)
                result["rows"].append(dict(width=width, macs_per_frame=macs, params=params, look=look, cls=name,
                                           batch=batch, train_s=took, **s))
            if args.save:
                out = mp.RESULTS / f"{args.save}.json"
                out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("\n* scored shifted back by `look` frames: an offline reference, not a real-time detector")
    if args.save:
        print(f"saved {(mp.RESULTS / f'{args.save}.json').relative_to(ROOT)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mels", help="compute the mel cache from the audio files")
    m.add_argument("--folder", default="C:/Users/garre/Music/TestTracks")
    m.add_argument("--only")
    m.add_argument("--force", action="store_true")
    t = sub.add_parser("train", help="train and score out of fold")
    t.add_argument("--only", help="comma-separated track id patterns")
    t.add_argument("--input", default="mel", choices=("mel", "bands"))
    t.add_argument("--widths", default="8,16,32,64")
    t.add_argument("--looks", default="2,4,18")
    t.add_argument("--folds", type=int, default=4)
    t.add_argument("--steps", type=int, default=2500)
    t.add_argument("--batch", type=int, default=48)
    t.add_argument("--amp", action="store_true", help="mixed precision (worth it on GPUs with tensor cores)")
    t.add_argument("--save", help="save as calibration/results/NAME.json")
    args = ap.parse_args()
    global AMP
    AMP = bool(getattr(args, "amp", False))
    {"mels": cmd_mels, "train": cmd_train}[args.cmd](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())

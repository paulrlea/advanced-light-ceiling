"""Scores the live vocal estimate (dsp.BandProcessor.vocal_power, measureVocal() in the firmware)
against the Demucs vocal stems of the DJ's library (calibration/library/stems/, from
separate_stems.py).

    python sim/vocal_score.py                      # every track with stems, 60 s from each
    python sim/vocal_score.py --seconds 30 --only "mau_p*"
    python sim/vocal_score.py --set CENTRE_SHARPNESS=4 --set VOCAL_TIME_FRAMES=5

For each track, the middle `--seconds` of the stereo mix go through BandProcessor frame by frame
(the vocal estimate as it would run live), and the vocal stem goes through the same band layout as
the reference. In the vocal range (150 Hz - 4 kHz) it reports:

- dominant band: on frames where the vocal is prominent (stem >= 25% of the mix's power in range),
  how often the estimate's loudest band is within 1 band of the stem's loudest band. This is what
  Frequency rings shows with its vocals pad on. The baseline is the plain mix's loudest band.
- leak: on frames with no vocal (stem < 2% of the mix in range), the estimate's power as a fraction
  of the mix's. The plain mix is 100% by definition.
- loudness r: correlation over all frames between the estimate's power in range and the stem's
  (both in dB). The baseline is the mix's power.

Rows: the plain mix (baseline), the estimate as dsp.py is set, and two variants with the
centre-panning test on (alone, and with the sustained/hit split). Nothing is written unless
--out is given. Audio is the user's music: results only, never the audio, go in the repo.
"""

import argparse
import fnmatch
import multiprocessing
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import dsp  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
STEMS = ROOT / "calibration" / "library" / "stems"
MUSIC = pathlib.Path(r"C:\Users\garre\Music\TestTracks")
LOW_HZ, HIGH_HZ = 150.0, 4000.0
PROMINENT, ABSENT = 0.25, 0.02


def track_id(path):
    """As separate_stems.track_id (kept in step by hand; it has no dependencies to import)."""
    out, last = [], "_"
    for ch in pathlib.Path(path).stem.lower():
        ch = ch if ch.isalnum() else "_"
        if ch != "_" or last != "_":
            out.append(ch)
        last = ch
    return "".join(out).strip("_")


CENTRE_TRY = 2.0  # centre-test sharpness for the comparison variants (dsp.py ships with it off)


class CentreOnly(dsp.BandProcessor):
    """The centre test alone, without the sustained/hit split."""

    def vocal_power(self, spec):
        k = self.vocal_bins
        left, right = spec[0, :k], spec[1, :k]
        p_sum = np.abs(left) ** 2 + np.abs(right) ** 2
        cross = left.real * right.real + left.imag * right.imag
        with np.errstate(divide="ignore", invalid="ignore"):
            score = np.maximum(np.where(p_sum > 0, 2.0 * cross / p_sum, 0.0), 0.0) ** CENTRE_TRY
        cumulative = np.concatenate([[0.0], np.cumsum(score * 0.5 * p_sum)])
        return (cumulative[self.vocal_edges[1:]] - cumulative[self.vocal_edges[:-1]]) * self.power_scale


class CentreAndSustained(dsp.BandProcessor):
    """dsp.py's estimate with the centre test switched on."""

    def vocal_power(self, spec):
        saved, dsp.CENTRE_SHARPNESS = dsp.CENTRE_SHARPNESS, CENTRE_TRY
        try:
            return super().vocal_power(spec)
        finally:
            dsp.CENTRE_SHARPNESS = saved


SHIPPED = "estimate (dsp.py as set)"
VARIANTS = {SHIPPED: dsp.BandProcessor, "centre test only": CentreOnly, "centre test + sustained": CentreAndSustained}


def score_track(job):
    path, seconds, overrides = job
    import soundfile as sf

    for name, value in overrides.items():
        setattr(dsp, name, type(getattr(dsp, name))(value))
    tid = track_id(path)
    info = sf.info(str(path))
    fs = info.samplerate
    start = max(0, int((info.duration - seconds) / 2 * fs))
    count = int(seconds * fs)
    x, _ = sf.read(str(path), start=start, frames=count, dtype="float32", always_2d=True)
    mix = np.ascontiguousarray(x.T if x.shape[1] > 1 else np.repeat(x.T, 2, axis=0))[:2]
    stem, stem_fs = sf.read(str(STEMS / tid / "vocals.flac"), dtype="float32")
    s0 = int(start * stem_fs / fs)
    stem = stem[s0:s0 + int(count * stem_fs / fs)]
    if stem_fs != fs:
        stem = np.interp(np.arange(int(len(stem) * fs / stem_fs)) * stem_fs / fs, np.arange(len(stem)), stem)
    stem = stem.astype(np.float32)[: mix.shape[1]]

    procs = {name: cls(fs) for name, cls in VARIANTS.items()}
    ref = dsp.BandProcessor(fs)
    any_proc = next(iter(procs.values()))
    n, hop = any_proc.n, any_proc.hop
    hz = any_proc.band_edges_hz
    in_range = (hz[:-1] >= LOW_HZ) & (hz[1:] <= HIGH_HZ)
    rows = {name: [] for name in procs}
    ref_rows, mix_rows = [], []
    for k in range(0, min(mix.shape[1], len(stem)) - n, hop):
        frame = mix[:, k:k + n]
        for name, proc in procs.items():
            proc.process(frame)
            rows[name].append(proc.vocal_power_raw[in_range])
        mix_rows.append(ref.band_power(frame).mean(axis=0)[in_range])
        s = stem[k:k + n]
        ref_rows.append(ref.band_power(np.vstack([s, s]))[0][in_range])
    return tid, {name: np.array(r) for name, r in rows.items()}, np.array(mix_rows), np.array(ref_rows)


def auc(pos, neg):
    """Probability that a random positive scores above a random negative (ties count half)."""
    if len(pos) == 0 or len(neg) == 0:
        return np.nan
    scores = np.concatenate([pos, neg])
    # 1-based ranks, averaged over ties
    order = np.argsort(scores, kind="mergesort")
    sorted_scores = scores[order]
    _, start, counts = np.unique(sorted_scores, return_index=True, return_counts=True)
    avg = np.empty(len(scores))
    for s, c in zip(start, counts):
        avg[order[s:s + c]] = s + (c + 1) / 2.0
    return (avg[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2.0) / (len(pos) * len(neg))


def metrics(est, mix, ref):
    """Dominant-band hit rate on prominent and on buried-vocal frames, leak on vocal-free frames,
    how well est/mix separates vocal from vocal-free frames (AUC), and loudness r."""
    mix_sum, ref_sum, est_sum = mix.sum(1), ref.sum(1), est.sum(1)
    floor = 1e-12
    frac = ref_sum / np.maximum(mix_sum, floor)
    prominent = (frac >= PROMINENT) & (ref_sum > 1e-9)
    buried = (frac >= 0.05) & (frac < PROMINENT) & (ref_sum > 1e-9)
    absent = (frac < ABSENT) & (mix_sum > 1e-9)
    hits = np.abs(est.argmax(1) - ref.argmax(1)) <= 1
    hit_rate = hits[prominent].mean() if prominent.any() else np.nan
    hit_buried = hits[buried].mean() if buried.any() else np.nan
    leak = est_sum[absent].sum() / max(mix_sum[absent].sum(), floor) if absent.any() else np.nan
    ratio = est_sum / np.maximum(mix_sum, floor)
    separation = auc(ratio[prominent], ratio[absent])
    a = 10 * np.log10(np.maximum(est_sum, 1e-10))
    b = 10 * np.log10(np.maximum(ref_sum, 1e-10))
    r = np.corrcoef(a, b)[0, 1] if a.std() > 0 and b.std() > 0 else np.nan
    return hit_rate, hit_buried, leak, separation, r, prominent.sum(), buried.sum(), absent.sum()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=60.0, help="seconds from the middle of each track")
    ap.add_argument("--only", default="*", help="glob on track ids")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="override a dsp.py vocal constant")
    ap.add_argument("--out", default=None, help="also write the table as Markdown here")
    args = ap.parse_args()
    overrides = dict(item.split("=", 1) for item in args.set)

    paths = [p for p in sorted(MUSIC.iterdir()) if p.suffix.lower() in (".mp3", ".wav", ".flac", ".aiff")]
    jobs = [(p, args.seconds, overrides) for p in paths
            if fnmatch.fnmatch(track_id(p), args.only) and (STEMS / track_id(p) / "vocals.flac").exists()]
    if not jobs:
        print("no tracks with vocal stems match")
        return 1
    with multiprocessing.Pool() as pool:
        results = pool.map(score_track, jobs)

    # Pool frames across tracks so tracks with more vocal count for more.
    names = list(VARIANTS)
    pooled = {name: [] for name in names + ["mix"]}
    refs, mixes, per_track = [], [], []
    for tid, rows, mix, ref in results:
        refs.append(ref)
        mixes.append(mix)
        for name in names:
            pooled[name].append(rows[name])
        pooled["mix"].append(mix)
        h_both = metrics(rows[SHIPPED], mix, ref)[0]
        h_mix = metrics(mix, mix, ref)[0]
        per_track.append((tid, h_mix, h_both, (ref.sum(1) / np.maximum(mix.sum(1), 1e-12) >= PROMINENT).mean()))
    ref_all, mix_all = np.concatenate(refs), np.concatenate(mixes)

    lines = [f"{len(jobs)} tracks, {args.seconds:g} s each, {len(ref_all)} frames; vocal range "
             f"{LOW_HZ:g}-{HIGH_HZ:g} Hz; overrides: {overrides or 'none'}",
             "",
             "| input | dominant band within 1: vocal prominent | : vocal buried | leak (no vocal) "
             "| vocal / no-vocal separation (AUC) | loudness r |",
             "|---|---|---|---|---|---|"]
    for name in ["mix"] + names:
        hit, hit_b, leak, sep, r, n_prom, n_bur, n_abs = metrics(np.concatenate(pooled[name]), mix_all, ref_all)
        lines.append(f"| {name} | {hit * 100:.0f}% | {hit_b * 100:.0f}% | {leak * 100:.0f}% | {sep:.2f} | {r:.2f} |")
    lines.append("")
    lines.append(f"frames: vocal prominent (>= {PROMINENT * 100:.0f}% of the mix's power in range) {n_prom}, "
                 f"buried (5-{PROMINENT * 100:.0f}%) {n_bur}, vocal-free (< {ABSENT * 100:.0f}%) {n_abs}")
    lines.append("")
    lines.append("Tracks with the most vocal (dominant band hit rate, mix -> estimate):")
    for tid, h_mix, h_both, prom in sorted(per_track, key=lambda row: -row[3])[:10]:
        lines.append(f"- {tid}: vocal prominent {prom * 100:.0f}% of frames, {h_mix * 100:.0f}% -> {h_both * 100:.0f}%")
    text = "\n".join(lines)
    print(text)
    if args.out:
        pathlib.Path(args.out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

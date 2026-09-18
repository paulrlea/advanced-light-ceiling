"""Split tracks into drum, bass and vocal stems, for music_profile.py's reference labels.

A kick is hard to tell from a bass note in the full mix, which is the whole problem the ceiling has.
In the drum stem of a source-separation model it isn't: nothing else is left in the low end. So the
reference labels are made from stems, offline, and the real-time detectors are scored against them.

This is the only step that needs PyTorch, so it runs in its own environment (see
calibration/README.md for the one-time setup):

    .venv-labels/Scripts/python.exe sim/separate_stems.py "C:/Users/garre/Music/TestTracks"
    .venv-labels/Scripts/python.exe sim/separate_stems.py <folder or files> --only "mau_p*"

Stems are written as mono FLAC to calibration/library/stems/<track id>/ (not committed: they are
the user's music). Tracks that already have stems are skipped, so it can be stopped and rerun.
"""

import argparse
import fnmatch
import pathlib
import sys
import time

import numpy as np
import soundfile as sf

ROOT = pathlib.Path(__file__).resolve().parent.parent
STEMS = ROOT / "calibration" / "library" / "stems"
AUDIO_TYPES = (".mp3", ".wav", ".flac", ".aiff", ".aif", ".ogg")
KEEP = ("drums", "bass", "vocals")
MODEL = "htdemucs"


def track_id(path):
    """A file-system-safe id from the file name; the same function names everything downstream."""
    out, last = [], "_"
    for ch in pathlib.Path(path).stem.lower():
        ch = ch if ch.isalnum() else "_"
        if ch != "_" or last != "_":
            out.append(ch)
        last = ch
    return "".join(out).strip("_")


def find_tracks(inputs, only=None):
    paths = []
    for item in inputs:
        p = pathlib.Path(item)
        if p.is_dir():
            paths += sorted(q for q in p.iterdir() if q.suffix.lower() in AUDIO_TYPES)
        elif p.exists():
            paths.append(p)
        else:
            print(f"missing: {p}")
    if only:
        patterns = [s.strip().lower() for s in only.split(",")]
        paths = [p for p in paths if any(fnmatch.fnmatch(track_id(p), pat) for pat in patterns)]
    return paths


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="folders or audio files")
    ap.add_argument("--only", help="comma-separated track id patterns, e.g. 'mau_p*'")
    ap.add_argument("--device", default=None, help="cuda or cpu (default: cuda when available)")
    ap.add_argument("--force", action="store_true", help="redo tracks that already have stems")
    args = ap.parse_args()

    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
    model = get_model(MODEL)
    model.eval()
    sources = list(model.sources)
    print(f"{MODEL} on {device} ({torch.cuda.get_device_name(0) if device == 'cuda' else 'slow: minutes per track'})")

    tracks = find_tracks(args.inputs, args.only)
    total_audio = total_time = 0.0
    for n, path in enumerate(tracks, 1):
        out_dir = STEMS / track_id(path)
        if not args.force and all((out_dir / f"{s}.flac").exists() for s in KEEP):
            print(f"[{n}/{len(tracks)}] {track_id(path)}: already done")
            continue
        started = time.perf_counter()
        x, fs = sf.read(str(path), dtype="float32", always_2d=True)
        x = x.T if x.shape[1] > 1 else np.repeat(x.T, 2, axis=0)
        wav = torch.from_numpy(np.ascontiguousarray(x[:2]))
        if fs != model.samplerate:
            import torchaudio
            wav = torchaudio.functional.resample(wav, fs, model.samplerate)
        # Demucs' own normalisation: by the mono mix's mean and deviation.
        ref = wav.mean(0)
        mean, std = ref.mean(), ref.std() + 1e-8
        with torch.no_grad():
            est = apply_model(model, ((wav - mean) / std)[None], device=device, split=True, overlap=0.25,
                              shifts=0, progress=False)[0]
        est = est * std + mean
        out_dir.mkdir(parents=True, exist_ok=True)
        for name in KEEP:
            mono = est[sources.index(name)].mean(0).cpu().numpy()
            sf.write(str(out_dir / f"{name}.flac"), np.clip(mono, -1.0, 1.0), model.samplerate, subtype="PCM_16")
        seconds = wav.shape[1] / model.samplerate
        took = time.perf_counter() - started
        total_audio += seconds
        total_time += took
        print(f"[{n}/{len(tracks)}] {track_id(path)}: {seconds / 60:.1f} min in {took:.0f} s "
              f"({seconds / took:.1f}x real time)")
    if total_time:
        print(f"\n{total_audio / 60:.0f} min of audio in {total_time / 60:.1f} min")
    return 0


if __name__ == "__main__":
    sys.exit(main())

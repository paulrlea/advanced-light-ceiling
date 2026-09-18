# Learned detectors: first test with trees (2026-09-17)

`sim/detector_lab.py` on the 78-track library, scored with the same rules as
[tech_house_baseline.md](tech_house_baseline.md) (detection within -20..+100 ms of a hit, weak hits
optional, one threshold for every track), so the F1 columns compare directly.

**How it was tested:** every track was scored by a model trained without it and without anything
else by its first-named artist (4 folds, 64 artists). Features are causal: each band's level now,
its change over 1, 2, 4 and 8 frames, the mean rise of nine runs of bands, and each range against
its own ~1 s average (205 numbers per frame, all cheap). `look` is how many frames (11.6 ms each)
after the hit's first frame the model decides.
**Not tested:** anything on the Teensy. The models saw `sim/dsp.py`'s view of the digital files, not
the analog front end; a model would need checking against real captures before it is trusted.

## Results (levels tap, deciding 2 frames after the hit unless noted)

| | today's analyzer | best threshold detector | one tree (depth 8) | forest (30 trees) | boosted trees |
|---|---|---|---|---|---|
| kick F1 | 0.85 (`bassHit`) | 0.90 | 0.92 | 0.94 | **0.95** |
| kick precision / recall | 0.76 / 0.96 | 0.87 / 0.93 | 0.89 / 0.94 | 0.95 / 0.94 | 0.96 / 0.94 |
| kick, worst tenth of tracks | 0.78 | 0.79 | 0.84 | 0.86 | 0.89 |
| snare F1 | none (`onset`: 0.44) | 0.63 | 0.64 | 0.66 | 0.65 |
| hat F1 | none (`onset`: 0.56) | 0.92 | 0.92 | 0.94 | **0.94** |
| decision nodes | | | 110-180 | 6,800-13,000 | 1,400-2,200 |
| median delay | 18 ms | 24-33 ms | 20-27 ms | 21-27 ms | 21-27 ms |

Boosted trees against the delay they are allowed:

| look (frames) | median delay | kick | snare | hat |
|---|---|---|---|---|
| 1 | 12-18 ms | 0.93 | 0.57 | 0.92 |
| 2 | 21-27 ms | 0.95 | 0.65 | 0.94 |
| 4 | 45-47 ms | 0.96 | 0.71 | 0.95 |
| 6 | 67-71 ms | 0.96 | 0.72 | 0.93 |

## What it says

- **Kicks: yes, it helps.** False detections fall from 1 in 4 (`bassHit` today) to 1 in 25 at nearly
  the same recall (0.94 against 0.96), and the hard tracks improve most (worst tenth 0.78 to 0.89). Even a single
  120-node tree beats the best threshold. It costs nothing in delay.
- **Hats: a small gain** (0.92 to 0.94). A threshold on the top bands was already good.
- **Snares and claps: only by waiting.** At the same delay as a threshold the trees are no better
  (0.65 against 0.63): 25 ms after the hit, a clap, a kick's click and a vocal consonant look alike
  in 32 bands. Allowed 45 ms they reach 0.71 (median track 0.76), then stop improving. Extra
  features for how many bands rise together and for left/right difference changed nothing (0.71).
  Whether the remaining errors are the detector's or the labels' (a vocal chop leaking into the drum
  stem reads as a snare) hasn't been separated; `plot` on the worst tracks is the next look.
- **The input still isn't the limit:** the same models on the band powers before smoothing (`raw
  amp`) score kick 0.94, snare 0.65, hat 0.94.
- **Cost on the Teensy:** trivial. Boosted trees are ~2,000 nodes per class (about 20 KB of flash at
  10 bytes a node) and ~70 trees of at most ~8 comparisons per frame, 86 times a second; the
  features are subtractions on a 9-frame history of the 32 bands.

## In the analyzer (2026-09-17)

`sim/export_drum_model.py` trained the three boosted-tree models on all 78 tracks and wrote them
into `effects/src/lc/DrumModelData.h` (75 / 62 / 74 trees, ~13,000 nodes, 172 KB of Teensy flash,
kept out of RAM). `lc::AudioAnalyzer` now reports `kickHit`, `snareHit`, `hatHit` and the three
probabilities, and `bassHit` comes from the kick model unless `AnalyzerTuning::kickModel` is 0.

Scored by `music_profile.py report --analyzer-only`, hits firing on a threshold crossing (kick 0.6,
snare 0.46, hat 0.64, refractory 80 ms):

| Output | F1 | Precision | Recall | Delay p50 / p90 | Per-track F1 p10 / p50 |
|---|---|---|---|---|---|
| `bassHit` = `kickHit` | 0.97 | 0.98 | 0.97 | 23 / 29 ms | 0.93 / 0.98 |
| `snareHit` | 0.84 | 0.81 | 0.87 | 47 / 53 ms | 0.71 / 0.85 |
| `hatHit` | 0.97 | 0.96 | 0.98 | 21 / 27 ms | 0.92 / 0.98 |
| `bassHit` with `kick_model=0` (the old rule) | 0.85 | 0.76 | 0.96 | 18 / 32 ms | 0.78 / 0.86 |

**These are in-sample numbers:** the same tracks trained the models. The out-of-fold results above
(kick 0.95, snare 0.71, hat 0.94) are what to expect on music the model hasn't seen; the in-sample
scores confirm the C++ port matches the Python (a mismatch would score far lower), not the
generalisation. The Teensy compile check passes (`CompileCheck`: RAM1 variables 44.6 KB against
41 KB before, flash data 172 KB); nothing has run on the board yet.

## Suggested next steps

1. Export the kick and hat boosted trees as a generated C++ header for `lc::AudioAnalyzer`, mirror
   it in the simulator, and score the real analyzer with `music_profile.py report --analyzer-only`.
2. Give snares a 4-frame (45 ms) decision and ask whether that delay is acceptable for the effects
   that would use it; look at the worst snare tracks' labels before investing more in the model.
3. A small 1-D convolutional net over the last ~8 frames is the natural next model if trees plateau;
   it is also affordable, but harder to export and inspect than trees.

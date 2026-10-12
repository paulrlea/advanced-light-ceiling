# Live vocal estimate vs Demucs vocal stems

`python sim/vocal_score.py` (2026-10-07). The estimate is `dsp.BandProcessor.vocal_power` /
`measureVocal()` in `Visualizer.ino`, which feeds `AudioFrame.vocal`. Reference: the htdemucs vocal
stem of each track (`calibration/library/stems/`). 78 tracks of the DJ library, the middle 60 s of
each, 402,813 frames at 86/s. Everything is measured in the vocal range, 150 Hz - 4 kHz.

## What was tried

1. **Centre test:** per FFT bin, 2 Re(L R*) / (|L|^2 + |R|^2): 1 where L and R match in level and
   phase, 0 for one side only. Lead vocals are usually panned dead centre.
2. **Sustained vs hits** (median-filter harmonic/percussive separation): per bin, the median over
   the last few frames (a note) against the median over 17 neighbouring bins this frame (a hit);
   the bin keeps h / (h + p).

## Results (shipped: centre test off, 5-frame time window, 17-bin frequency window)

| input | dominant band within 1: vocal prominent | : vocal buried | leak (no vocal) | vocal / no-vocal separation (AUC) | loudness r |
|---|---|---|---|---|---|
| mix | 83% | 41% | 100% | 0.50 | 0.39 |
| estimate (shipped) | 81% | 43% | 54% | 0.64 | 0.41 |
| centre test only | 78% | 30% | 73% | 0.48 | 0.32 |
| centre test + sustained | 75% | 31% | 37% | 0.59 | 0.35 |

Frames: vocal prominent (stem >= 25% of the mix's power in range) 117,571; buried (5-25%) 70,515;
vocal-free (< 2%) 190,883.

- **dominant band:** how often the input's loudest band is within one band of the vocal stem's
  (what Frequency rings shows with its vocals pad on).
- **leak:** the input's power on vocal-free frames, as a fraction of the mix's.
- **AUC:** how well estimate/mix power separates vocal frames from vocal-free ones (0.5 = not at all).

Sweep of the windows (30 s per track, centre test off; the first column is the dominant-band rate
with the vocal prominent):

| time window | 5 | 9 | 15 |
|---|---|---|---|
| dominant band | 84% | 81% | 79% |
| leak | 45% | 36% | 33% |
| AUC | 0.64 | 0.64 | 0.64 |

The frequency window (9, 17 or 33 bins) moved the dominant-band rate by at most 3 points and the
AUC by 0.01. (That sweep's "sustained only" row averaged L and R before the FFT power, so its leak
reads lower than the shipped estimate's, which averages the two channels' powers.)

## Conclusions

- **The centre test doesn't work on this library.** On its own it separates vocal from vocal-free
  frames no better than chance (AUC 0.48), and adding it to the sustained split loses vocal (the
  dominant-band rate falls 6-9 points). In these house mixes the kick, bass and lead synths are as
  centred as the vocal, and vocals carry stereo reverb and doubles. It is kept in the code behind
  `CENTRE_SHARPNESS` (0 = off).
- **The sustained split mostly removes drums.** It halves what leaks through on vocal-free frames
  and keeps the dominant band as well as the mix does, but separates vocal from no vocal only
  weakly (AUC 0.64). Sustained synths and bass pass as "vocal".
- **The shorter time window is better for following pitch** (84% vs 79%) and responds faster
  (about 2 frames, 23 ms, of median lag), at the cost of more leak. Gliding notes are partly
  suppressed by any time median: a sweeping test tone tracked worse with the vocals pad on.
- **For real vocal isolation**, a neural separator is needed (offline stems + track identification,
  or a model running on the PC); see the discussion in the session that added this.

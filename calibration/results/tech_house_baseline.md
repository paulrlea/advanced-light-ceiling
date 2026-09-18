# Library profile: tech house set, baseline (2026-09-17)

`python sim/music_profile.py report --save tech_house_baseline` on the 78 tracks in
`C:\Users\garre\Music\TestTracks` (412 min), analyzer at its defaults, Visualizer parameters at their
defaults. Numbers are in [tech_house_baseline.json](tech_house_baseline.json); figures in
[tech_house_baseline/](tech_house_baseline/).

**What was verified:** the labeller's `selftest` (every hit of a generated track found, timing within
1.1 ms); label plots of five real tracks checked by eye against the drum stem's spectrogram; the
report's retuning prediction for `bass_hit_rise` confirmed by running the real analyzer with it
(below). **Not verified:** the labels by ear (`audition` is there for that), and anything on the
Teensy itself: the chain is `sim/dsp.py` fed the digital files, so the analog front end, ADC noise
and the DJ mixer's level aren't in these numbers.

## The music

- **Tempo:** 124-138 BPM, median 130; 75 of 78 tracks between 125 and 135. Every track is constant
  tempo (within 0.01 BPM of a whole number).
- **Kicks:** 39,166. 93% are on the beat, 4% on the "&". In the grooves nearly every track has one
  per beat; 6 tracks stand out (syncopated extra kicks, or the kick high-passed for long stretches).
- **Snares and claps:** 27,880. 64% on a beat (the backbeat, on top of a kick), 18% on the "&".
- **Hats:** 37,627 that aren't on top of a clap; 84% on the "&" (the off-beat hat).
- **Bass notes with a hard attack:** 51,532, spread over the 16ths between the kicks, a third off
  the 16th grid altogether. This is the kick detector's main source of false detections.
- **Kick lift** (how far a kick raises the mix's low end): median 11.5 dB, 10th percentile 4.6 dB;
  5% of kicks lift it less than 3 dB. The low end is rarely so full that the kick disappears in it.
- **Sections:** most tracks have 2-4 breaks of 16+ beats that end in a drop (196 drops labelled).

## The analyzer as it is

| Output | Scored as | F1 | Precision | Recall | Delay (median / p90) | Per-track F1 (p10 / p50 / p90) |
|---|---|---|---|---|---|---|
| `bassHit` | kick | 0.85 | 0.76 | 0.96 | 18 / 32 ms | 0.78 / 0.86 / 0.93 |
| `onset` | kick | 0.62 | 0.46 | 0.91 | 6 / 15 ms | 0.49 / 0.61 / 0.78 |
| `onset` | snare | 0.44 | 0.29 | 0.86 | 24 / 30 ms | 0.31 / 0.43 / 0.59 |
| `onset` | hat | 0.56 | 0.49 | 0.66 | 24 / 30 ms | 0.21 / 0.53 / 0.85 |

- **`bassHit` finds the kicks (96%) but one detection in four is false,** and half of those sit on a
  bass note.
- **`onset` isn't any one drum.** It fires on 91% of kicks, 86% of snares and 66% of hats alike, so
  an effect driven by it can't tell them apart. There is no snare or hat output at all.

## What retuning alone reaches

| Feature | For | Best F1 | At threshold | Now |
|---|---|---|---|---|
| `bassRise` | kick | 0.91 (P 0.90, R 0.93) | 0.144 | `bass_hit_rise` = 0.1 |
| `trebleRise` | hat | 0.89 (P 0.85, R 0.92) | 0.051 | no hat output |
| `midRise` | snare | 0.58 | 0.109 | no snare output |

**Confirmed with the real analyzer:** `--analyzer bass_hit_rise=0.144` takes `bassHit` on kicks from
F1 0.85 to 0.90 (precision 0.76 to 0.87, recall 0.96 to 0.93), median delay 18 to 23 ms.

## The best simple detector on each input

Mean rise over k frames of a run of bands, one threshold for the whole library.

| Class | levels (today) | raw amp | raw dB | fast amp (12 ms FFT) | Best bands (levels) |
|---|---|---|---|---|---|
| kick | 0.90 | **0.94** | 0.72 | 0.88 | 3-4 (108-151 Hz), k = 2 |
| snare | **0.63** | 0.57 | 0.48 | 0.55 | 18-25 (1.2-5.2 kHz), k = 6 |
| hat | **0.92** | 0.90 | 0.82 | 0.88 | 27-30 (6.3-13.3 kHz), k = 2 |
| bass note | 0.52 | 0.56 | 0.48 | 0.56 | 3-4 (108-151 Hz) |

- **Kicks: look at 108-151 Hz, not at everything under 250 Hz.** That is where a kick's punch is and
  the bass line's sub isn't (`bands.png`: a one-band kick detector peaks in bands 2-4 and falls off
  below and above). `bassRise` averages bands 0-7.
- **The smoothed levels are not what holds detection back.** Moving kick detection ahead of the
  smoothing (`raw amp`) gains 0.04 F1; for snares and hats the levels are as good or better. Rises
  in dB are clearly worse than rises in amplitude everywhere, because a side-chained bass line
  swelling back is a big rise in dB and a small one in amplitude.
- **A short FFT buys time, not accuracy:** median delay 10-15 ms instead of 24-35 ms, at slightly
  lower F1. Only worth it if the lights feel late once they run on the real ceiling.
- **One threshold is nearly enough for kicks and hats:** a per-track threshold would lift the median
  track from 0.92 to 0.95 (kick) and 0.93 to 0.96 (hat).
- **Snares and claps are the open problem.** No band-rise detector passes 0.63, and tracks vary
  widely (p10 0.33). Two-thirds of them land on a kick, and vocals and synth stabs rise in the same
  bands. The labeller's own trick is the likely way in: a snare or clap is mid-band energy that is
  *still there* 35-90 ms later, where a kick's click and a closed hat are gone.
- **Hardest tracks for a kick detector** (levels): Beltran - Warning 0.58, ChaseWest - Don't Trust Em
  0.64 (a rumble thump behind every kick), Mau P - Beats For The Underground 0.70, J.Lo - On The Floor
  0.72 (kick lift 0-4 dB), ChaseWest - Glory 0.76.

## Suggested next steps

1. Set `bass_hit_rise` to about 0.14 (measured above), then try narrowing `bassRise`'s bands to
   roughly 86-172 Hz and measure again with `report --analyzer-only --compare tech_house_baseline`.
2. Add a hat output: `trebleRise` over ~0.05 (F1 0.89 as is; 0.92 on bands 27-30).
3. Design a snare/clap detector around sustained mid-band energy and score it here before building
   effects on it.

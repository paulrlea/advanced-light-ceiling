# Track identification by landmark fingerprint: results (2026-09-18)

Can the ceiling tell which track is playing from the FFT it already computes, how fast, and what
does the database cost? Measured offline with `sim/fingerprint.py` on the DJ's 78-track library
(412 min, tech house 124–138 BPM). Raw numbers: `fingerprint_lean.json`, `fingerprint_dense.json`.

## Setup

- **Fingerprint:** Shazam-style landmarks on the Teensy's own spectrogram (2048-point FFT every
  512 samples, 21.5 Hz bins, L/R power averaged, 43 Hz–5 kHz). Peaks are local maxima of a
  ±6-frame × ±12-bin rectangle standing 8 dB above the frame's local mean; each is paired with the
  next 3 peaks 35–730 ms later (`lean`) or, with 2 peaks per frame and 4 pairs, `dense`. A hash is
  (anchor bin, bin difference, frame difference), 21 bits; a database entry is hash + track + frame.
- **Database:** 68 tracks (10 held out as "unknown", with their duplicate recordings), hashes more
  common than 200 entries dropped (3% of the database).
- **Query:** 10 s excerpts, scored every 0.5 s. Each live hash is looked up with the frame
  difference ±1 (rounding tolerance) under a set of speed hypotheses: `none` (1.00 only),
  `stretch` (0.92–1.08 in 1% steps, key lock) or `both` (those plus 16 resampling hypotheses, where
  the bins scale too). Matches vote for (track, offset); the best pile is the score.
- **Decision:** the score must reach a threshold *and* be twice the runner-up track's. The
  threshold is set one vote above the highest score any unknown excerpt reached in 10 s (960
  unknown excerpts), so the false-positive rate in the tables is 0.0% by construction and the
  price shows up as identification time.
- **Conditions:** 4 excerpts per track, 272 per condition. `clean`; `stretch±8`, `stretch+4` =
  key-locked speed change by a basic phase vocoder; `wsola±` = the same by WSOLA (time-domain,
  keeps transients); `resample+8` = 8% faster with the pitch following; `basscut` = high-pass at
  200 Hz (a DJ's bass kill); `blend0` = mixed with another library track at equal RMS;
  `blend-6` = this track 6 dB under the other. DJ software's key lock sits somewhere between the
  phase vocoder (pessimistic) and WSOLA (optimistic).

## Database cost

| Profile | Hashes/s | 78 tracks (412 min) | Per track | 1000 tracks |
|---|---|---|---|---|
| lean | 61 | 1.51 M entries, 12.1 MB at 8 B (7.6 MB at 5 B) | 19,400 entries, 155 kB | 155 MB |
| dense | 105 | 2.59 M entries, 20.7 MB (13.0 MB at 5 B) | 33,200 entries, 266 kB | 266 MB |

The hash space (2^21) is used unevenly: a random lookup returns 36 entries on average (weighted by
how often a hash occurs), the busiest hash 3,508 times. Capping buckets at 200 entries drops 3% of
the database and brings the average to 13.

## Identification (lean profile, 0 false positives on 960 unknown excerpts)

`found` = correct track (or its duplicate recording) fired first; `other` = the blended-in track
fired first, which is also right; `miss` = nothing fired within 10 s. Median and p90 are seconds to
identification when it happened.

| Condition | Hypotheses | Found | Other | Wrong | Miss | ≤3 s | ≤5 s | Median | p90 |
|---|---|---|---|---|---|---|---|---|---|
| clean | none (thr 47) | 253 | | 0 | 19 | 240 | 251 | 1.5 | 3.0 |
| basscut | none | 247 | | 0 | 25 | 173 | 220 | 2.5 | 5.5 |
| blend0 | none | 98 | 106 | 0 | 68 | 48 | 79 | 3.5 | 6.5 |
| blend-6 | none | 38 | 193 | 1 | 40 | 12 | 24 | 4.0 | 6.7 |
| stretch+8 (vocoder) | none | 45 | | 0 | 227 | 6 | 18 | 5.5 | 9.3 |
| clean | stretch (thr 85) | 252 | | 0 | 20 | 167 | 233 | 2.5 | 4.5 |
| wsola+4 | stretch | 191 | | 0 | 81 | 18 | 86 | 5.5 | 9.0 |
| wsola+8 | stretch | 213 | | 0 | 59 | 38 | 120 | 5.0 | 8.5 |
| stretch+4 (vocoder) | stretch | 154 | | 0 | 118 | 2 | 38 | 6.5 | 9.0 |
| stretch+8 (vocoder) | stretch | 155 | | 0 | 117 | 0 | 28 | 7.0 | 9.0 |
| stretch−8 (vocoder) | stretch | 143 | | 0 | 129 | 0 | 26 | 6.5 | 9.0 |
| resample+8 | stretch | 0 | | 0 | 272 | | | | |
| clean | both (thr 89) | 252 | | 0 | 20 | 162 | 232 | 2.5 | 4.5 |
| resample+8 | both | 221 | | 0 | 51 | 12 | 116 | 5.0 | 7.5 |
| wsola+8 | both | 213 | | 0 | 59 | 38 | 119 | 5.0 | 8.5 |
| blend0 | both | 79 | 95 | 0 | 98 | 11 | 39 | 5.5 | 8.5 |

Dense profile, same protocol: clean 264/272 (median 1.0 s), vocoder stretch ±8 under `stretch`
225 and 221 found (median 5.0 s), resample+8 under `both` 247 (3.5 s), blends 126+112 / 48+205.
Better recall on damaged audio, no faster, at twice the database and lookups. (Run before the
sample-rate fix below, with a different hold-out set and thresholds 44 / 108 / 112, so compare it
loosely.)

## Position in the track (`fingerprint.py position`, 78 tracks × 3 excerpts, lean)

Every vote is for a (track, offset) pair, so identification comes with the position: the median
offset of the winning pile. Checked against the true excerpt start:

| Condition | Listening | Identified | Right position | Error when right (median / p95 / max) |
|---|---|---|---|---|
| clean | 3 s | 215/234 | 208 (97%) | 3 / 6 / 6 ms |
| clean | 10 s | 227/234 | 218 (96%) | 3 / 6 / 6 ms |
| key-locked +6% (WSOLA), 17 hypotheses | 3 s | 40/234 | 40 (100%) | 16 / 32 / 44 ms |
| key-locked +6% (WSOLA), 17 hypotheses | 10 s | 180/234 | 176 (98%) | 36 / 66 / 134 ms |

- **Every wrong position is off by a whole number of bars** (−80 to +48; mostly 4, 8, 16): dance
  tracks repeat loops sample for sample, so two places in the track are the same audio. None were
  off by anything else.
- **The ambiguity announces itself:** in every wrong case another position of the same track held
  73–100% of the winner's votes (the typical runner-up holds 25–30%). A rule of "don't trust the
  position while a second pile is within 70%" would have caught all of them, at the cost of
  waiting in the 13 of 227 excerpts where the right answer was also nearly tied. Listening longer
  resolves it when the repetition ends (a fill, a new layer); until then the beat phase is still
  right, only the bar count is unknown.
- **Under a tempo change the error grows with listening time** (16 → 36 ms) because the speed is
  only known to the nearest 1% hypothesis; 0.5% of 10 s is 50 ms. A kick phase-lock on the stored
  kick times (from the stems) would hold this to a frame; the fingerprint only needs to get within
  half a beat (~230 ms), which it does.

**Sample rates:** 7 of the 78 tracks are 48 kHz. The first runs fingerprinted them on their own
23.4 Hz bin grid, which was self-consistent in the test but wrong for a real database (the Teensy
always hears 44.1 kHz) and put their positions 8.8% off. `load_audio` now brings everything to
44.1 kHz; the lean tables above are from the rerun with that fix (2026-09-21; the first run found 2–8% more
in each row under slightly lower thresholds, 45 / 76 / 81, because its hold-out set differed), the
dense summary from before it.

## What the numbers say

- **Clean or EQ'd audio identifies in 1–3 s** with no wrong answers. The input is line level from
  the mixer, not a phone in a room, so this is the normal case.
- **Blends resolve to one of the two tracks** about 75% of the time within 10 s (204 of 272 at equal level); the louder one
  wins. During a DJ transition the incoming track is quiet for 30–60 s, so the ceiling keeps the
  outgoing track until the new one dominates, which is the right behaviour.
- **Key-locked tempo changes are the weak spot:** 53–78% found, median 5–7 s, depending on
  how much the stretcher smears the peaks. The speed itself barely matters (+4% and +8% score the
  same); what matters is the stretching algorithm. Real DJ software is better than the phase
  vocoder here but not as clean as WSOLA.
- **Pitch-following speed changes need the extra 16 hypotheses** (`both`), then 81% identify with
  a 5 s median.
- **More hypotheses cost time, not accuracy:** the noise floor of unknown tracks rises with the
  number of lookups (threshold 47 → 85 → 89 votes), and so does the time to reach it (clean median
  1.5 → 2.5 s). A live BPM estimate that picks *one* speed hypothesis per candidate track would
  give the `none` numbers under a tempo change. The autocorrelation estimator in
  `fingerprint.py tempo` is within 2% of the labelled BPM in 84% of 8 s windows (no octave errors,
  16% off during breaks and ambiguous passages), which is the missing piece.
- **Looser thresholds are not worth it:** at the 98th percentile of unknown scores (2% of unknown
  10 s excerpts fire) vocoder-stretch recall rose from 176 to 241 of 272 and clean median from 1.5
  to 1.0 s (first run), but an unknown track playing for minutes would almost certainly trigger a false
  identification. Keep the strict threshold and require the same answer twice.

## Compute (this PC, single process, numpy)

| Step | Cost per 10 s of audio |
|---|---|
| Fingerprinting (FFT, peaks, hashes) | 185 ms |
| Matching, `none` | 2,400 lookups, 11 ms |
| Matching, `stretch` (17 hypotheses × 3 variants) | 41,000 lookups, 128 ms |
| Matching, `both` (33 × 3) | 80,000 lookups, 326 ms |

So identification is 2–3% of one core here, or a few tens of percent of one Le Potato core (a
Cortex-A53 is roughly 10–20× slower than this machine per core). On the Teensy the FFT and peak
picking are already paid for; the lookups are the constraint: 240/s (`none`) is fine even from SD
with a RAM bucket index, 4,000–8,000/s (`stretch`/`both`) wants the database in PSRAM.

## Limits

- One library, one genre. The library has 4 duplicate recordings (found by the matcher itself and
  handled), which is worth knowing for any real set list.
- Excerpts start at random positions in the track, as if listening began mid-song; real
  identification would also run continuously and could accumulate evidence longer than 10 s.
- No ADC noise or analog front end modelled; the Teensy's 0.04% sample-rate difference ignored.
- The phase vocoder and WSOLA here are basic implementations, so the stretch rows bracket, rather
  than measure, DJ software.
- A BPM prior does nothing for this library: ±4% keeps 95% of the database, ±8% all of it
  (`fingerprint.py stats`).

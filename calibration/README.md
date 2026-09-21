# Calibration against real music

Two tools, two questions:

| Tool | Question | Works on | Truth |
|---|---|---|---|
| `sim/music_profile.py` (below) | Can the ceiling find the kicks, snares, hats and bass notes in this DJ's music, and what would it take? | whole tracks of a library | drum hits labelled from separated stems |
| `sim/calibrate.py` ([further down](#calibration-set)) | How does each effect look on real music? | 30 s segments | a beat grid |
| `sim/fingerprint.py` ([below](#track-identification-simfingerprintpy)) | Can the ceiling tell which track is playing, how fast, at what memory cost? | whole tracks of a library | the library itself, with tracks held out |

Use the profile to design and tune detection; use the calibration set to see what the effects do with it.

## Library profile (`sim/music_profile.py`)

**Why stems.** In a full mix a kick shares the low end with the bass line and a clap shares the mids
with vocals and synths, which is exactly why the ceiling struggles, and why a reference detector
working on the mix struggles too. A source-separation model (Demucs) splits each track into drums,
bass and vocals. In the drum stem nothing else is in the way, so simple band envelopes label the
hits reliably (`sim/music_labels.py` has the rules). The real-time detectors, which only ever see
the mix, are then scored against those labels.

### One-time setup

Separation needs PyTorch, which lives in its own environment so the project's Python stays small:

```
python -m venv .venv-labels
.venv-labels/Scripts/python.exe -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu126
.venv-labels/Scripts/python.exe -m pip install demucs soundfile numpy
```

### Workflow

```
.venv-labels/Scripts/python.exe sim/separate_stems.py "C:/Users/garre/Music/TestTracks"   # GPU; skips finished tracks
python sim/music_profile.py scan "C:/Users/garre/Music/TestTracks"    # labels + the Teensy's view of every track
python sim/music_profile.py library                                   # what is in the music
python sim/music_profile.py report --save tech_house_baseline         # scores and figures (about 8 min)
python sim/music_profile.py report --analyzer-only --analyzer bass_hit_rise=0.144 --compare tech_house_baseline   # 1 min
python sim/music_profile.py plot "mau_p_neck*" --at 2:00              # check a track's labels by eye
python sim/music_profile.py audition "mau_p_neck*" --at 2:00          # ... and by ear: clicks over the music
python sim/music_profile.py selftest                                  # the labeller on a generated track
```

- **Timings (this laptop, 78 tracks, 412 min of music):** separation 40 min on the GTX 1650 (11x real
  time), `scan` 12 min, `scan --relabel` 8 min (after changing `music_labels.py`; keeps the Teensy's
  view), `report` 8 min, `report --analyzer-only` 1 min.
- **Nothing from the music is committed** except reports: stems (2.6 GB) and per-track caches
  (180 MB) live in `calibration/library/`, which git ignores. A new library is a new folder to
  `separate_stems.py` and `scan`; `--only "pattern*"` narrows any command to some tracks.
- **After changing `Visualizer.ino` / `sim/dsp.py`:** `scan --force`, because the cached Teensy view
  is made with `dsp.py`.

### The labels

| Class | Rule (on the stem) |
|---|---|
| `kick` | a jump in the drum stem's low end (30-150 Hz) |
| `snare` | snares and claps: a jump in its mids (1-4 kHz) still there 35-90 ms later. A kick's click and a closed hat reach the mids too, but are gone by then |
| `hat` | a jump in its top end (8-16 kHz) still there 15-40 ms later |
| `bass` | a jump in the bass stem's low end (30-250 Hz): a bass note with a hard attack, the thing a kick detector confuses with a kick |

- **Each track sets its own thresholds.** Drum sounds in dance music are samples, so hit strengths
  cluster tightly and the gap between a hit and bleed is wide.
- **Strength** is relative to the track's typical hit of that class (1.0). Hits under 0.5 are
  *optional*: a detector isn't asked to find them and isn't blamed for finding them. That covers
  ghost notes, high-passed kicks in a build, and the click-less "rumble" thump some tracks put a
  16th after every kick.
- **Also labelled:** the beat grid (whole-track tempo to ~0.001 BPM, following small drift), whether
  the kick is playing on each beat, `groove` / `break` / `build` sections and drop times, and each
  stem's level per frame (who is playing when).
- **How far to trust them:** `selftest` finds every hit of a generated track within 1.1 ms and marks
  its rumble thumps optional. On real tracks the check is `plot` and `audition`; spectrograms of
  five tracks were checked by eye when this was built. Separation isn't perfect: a sub-heavy bass
  line can leak into the drum stem and read as weak kicks (they land in the optional range), and a
  vocal chop can leak a "snare". If labels ever look like the limit, rerun `separate_stems.py` with
  a stronger model on a bigger GPU; nothing else changes.

### What `library` prints

Per track: BPM, how well the kicks lock to the grid, tempo drift, the share of beats with the kick
running, drops, strong hits per groove beat by class, and **kick lift**: how many dB a kick raises
the mix's low end (the raw tap's bands under 150 Hz). A rolling bass line that fills the gaps
between kicks pulls the lift towards 0, which is what makes a track hard. Then for the library: the
BPM spread, and where in the beat each class falls.

### What `report` measures

A detection counts for a hit if it lands from 20 ms before to 100 ms after it (past that a flash
reads as late). Scores are pooled over every hit in the library; `per-track F1` shows the spread.

1. **The analyzer as it is:** `bass_hit` and `onset` from the real `lc::AudioAnalyzer` (the
   simulator's DLL), scored as each class, with the delay and what the false detections sat on.
2. **The analyzer's features at their best threshold:** what retuning alone could reach.
3. **The best simple detector on each tap.** A tap is a view of the audio a detector could be given:

   | Tap | What it is |
   |---|---|
   | `levels` | what the analyzer gets today: 32 bands after smoothing, auto-gain, gamma and 8 bits |
   | `raw dB`, `raw amp` | the firmware's band powers before all that, relative to the auto-gain reference, in dB or in linear amplitude |
   | `fast dB`, `fast amp` | 8 bands from a 512-sample window (12 ms instead of 46): what a second, short FFT would add |

   The detectors are the mean rise over k frames of a run of bands, against one threshold for every
   track; every run of bands and k = 1-6 is tried. `own thr` is the median F1 if each track could
   have its own threshold: a big gap to the pooled F1 says an adaptive threshold would pay.
4. **Figures** (with `--save NAME`, in `results/NAME/`): `signatures.png`, the average change in every
   band around each kind of hit, and `bands.png`, how well a one-band detector does in each band.

A detector much better on `raw` or `fast` than on `levels` says move detection ahead of the
smoothing or add a short FFT; no better says the limit is the detector's logic, not its input.

### Results so far

See [results/tech_house_baseline.md](results/tech_house_baseline.md).

### Learned detectors (`sim/detector_lab.py`)

Trains small per-class classifiers (one tree, a forest, boosted trees) on the scanned library and
scores them with the report's rules, out of fold and split by artist, so the numbers compare
directly with the baseline. It needs scikit-learn, which lives in `.venv-labels`:

```
.venv-labels/Scripts/python.exe sim/detector_lab.py --save my_run                      # ~35 min: 3 classes x 3 models
.venv-labels/Scripts/python.exe sim/detector_lab.py --classes snare --models gbt --look 2,4,6   # ~2 min per row
```

First results: [results/classifier_trees.md](results/classifier_trees.md).

**Putting a model in the analyzer:** `.venv-labels/Scripts/python.exe sim/export_drum_model.py`
trains the kick, snare and hat boosted trees on every scanned track and writes
`effects/src/lc/DrumModelData.h`; `lc::DrumModel` (effects/src/lc/DrumModel.cpp) computes the
same features and walks the trees on the Teensy and in the simulator. Then
`python sim/music_profile.py report --analyzer-only --compare tech_house_baseline` scores the real
analyzer (remember those tracks trained the model, so read the out-of-fold numbers from
`detector_lab.py` for what to expect on new music), and the Teensy compile check from the README
proves it still fits. `--analyzer kick_model=0` scores the old `bassRise` rule for comparison.

## Track identification (`sim/fingerprint.py`)

Groundwork for an auto mode: if the ceiling knows which track is playing and where in it, it can
use pre-computed song data (drops, sections, drum hits) instead of guessing. This tool answers
whether that identification can come from the audio alone, with the FFT the Teensy already computes,
and what it costs. No DJ-software integration is assumed.

```
python sim/fingerprint.py build "C:/Users/garre/Music/TestTracks"   # fingerprint the library (3 min, cached)
python sim/fingerprint.py stats                                     # database size, what a BPM prior would keep
python sim/fingerprint.py eval --save lean                          # identification test (~25 min)
python sim/fingerprint.py report lean --margin 3 --fp-quantile 0.98 # other decision settings, no rerun
python sim/fingerprint.py position                                  # does the match also give the place in the track? (3 min)
python sim/fingerprint.py tempo                                     # live BPM estimator vs. the labelled BPM
```

**Method** (Wang 2003, the Shazam scheme, on the Teensy's own spectrogram): spectral peaks are
paired into (anchor bin, bin difference, frame difference) hashes; the database holds every hash of
every track with its position. Live hashes are looked up, each match votes for (track, offset), and a
real match piles votes on one offset. A DJ's speed change scales the frame differences (and the
bins, without key lock), so the lookup is repeated under speed hypotheses (`none`, `stretch`
= ±8% key-locked, `both` = plus resampling) with ±1 frame tolerance. Two profiles: `lean` (~60
hashes/s) and `dense` (~105/s).

**What `eval` does:** holds 10 tracks out of the database (with their duplicate recordings, which
the matcher finds first), plays 4 excerpts of every track under DJ-style conditions (clean, key-locked
±8% and +4% by phase vocoder and by WSOLA, resampled +8%, bass cut, blended with another track at
0 and −6 dB), and scores every 0.5 s. The decision threshold is set so that no held-out excerpt ever
fires, so false positives are 0% by construction and the cost shows up as time to identify. Raw rows
are dumped next to the fingerprints so `report` can try other margins and quantiles.

**Results:** [results/fingerprint.md](results/fingerprint.md). In short (2026-09-18, lean profile):
clean audio identifies in 1.5 s median with no wrong answers; a bass kill costs nothing; blends
resolve to one of the two tracks 80% of the time; key-locked tempo changes are the weak spot
(65–83% found, 4.5–6.5 s, depending on the stretching algorithm); the match also gives the position
in the track to 3 ms (36 ms under a tempo change), except in 4% of cases where it lands a whole
number of bars away on an identical loop, which a near-tied second pile gives away; the database is
155 kB per track, and matching is 11–330 ms per 10 s of audio on the PC depending on the hypothesis set.

---

# Calibration set

Segments of real tracks, reduced to the 32 band levels the Teensy would see, with reference kick and
beat labels. `sim/calibrate.py` plays them through the real effect library to measure how the audio
analyzer and each effect respond, so detection settings and effects can be tuned with numbers
instead of the synthetic demo loop.

```
segments.json          the manifest: which file, where, how long, genre, BPM, drop times
segments.example.json  the format, with made-up entries
bands/<id>.npz         imported segments: band levels at 86 frames/s + reference labels (committed)
results/<name>.json    saved reports, for before/after comparisons (committed when named)
audio/                 optional place for audio files (not committed; the manifest can point anywhere)
```

**No audio is stored in the repo,** only band levels and labels, which can't be turned back into music.

## Workflow

Run from the repo root with the full Python path from `CLAUDE.md`.

1. **Propose segments from whole tracks** (reads the files, finds steady kick sections and breakdowns):
   ```
   python sim/calibrate.py suggest techno "D:/Music/Techno/track a.mp3" "D:/Music/Techno/track b.flac" --add
   ```
   Each track gives a `groove` segment (30 s from its longest run of steady kicks) and a
   `build+drop` segment for each breakdown of 8 s or more (16 s before the kicks return to 16 s after).
   Check the proposals in `segments.json`: fix a BPM from your DJ software if it differs, move a drop
   time, or delete segments that aren't representative.
   **Or record a set as it plays** (no files needed; a DJ set has no clean track boundaries, so
   it is cut into back-to-back segments instead):
   ```
   python sim/record_loopback.py --minutes 18 --out calibration/audio/set_hard_dance.flac
   python sim/calibrate.py chunk calibration/audio/set_hard_dance.flac --genre hard_dance
   ```
   The recording is whatever the PC plays (after app volume), notifications included, and stays in
   `calibration/audio/`. Segments from a set have `section: set`, no drop labels and an estimated BPM.
2. **Import:** `python sim/calibrate.py import` (or `--only id1,id2`). It prints each segment's BPM,
   the manifest's BPM against the estimate (`<- check` if they differ by more than 1.5), and how many
   reference kicks it found per beat. For four-on-the-floor sections that should be close to 1.00.
3. **Measure:** `python sim/calibrate.py report --save baseline`. Add `--genre techno` to look at one
   genre, `--effects ""` for the analyzer only, `--effects "Pulse,Beat tiles"` for some effects.
4. **Tune and compare:** try analyzer settings without rebuilding
   (`--analyzer bass_hit_rise=0.06 --compare baseline`), or `sweep` the kick settings. Change code,
   then `report --compare baseline` again.

`python sim/calibrate.py selftest` checks the importer and the reference detector on a generated
track whose kick times are known.

## What to put in the set

Start with **house, techno and hard dance**; the plan is an analyzer profile per genre, so keep the
`genre` labels consistent: `house`, `techno`, `hard_dance`.

- **Per genre:** 5-8 tracks from what you actually play, from different producers and eras, so
  mastering loudness and bass sound vary.
- **Per track:** a groove section and one build-and-drop. `suggest` finds both.
- **Include awkward material on purpose:** rolling basslines that nearly hide the kick, kick-less
  breakdowns with heavy sub, distorted hard dance kicks, tracks mastered very loud and very quiet.
- **BPM:** take it from Serato/djay where you have it. The reference beat grid uses it.

## The manifest

```json
{
  "audio_dir": "D:/Music",
  "segments": [
    {"id": "techno_track_a_groove", "file": "Techno/track a.mp3", "start": "2:08", "duration": 30,
     "genre": "techno", "section": "groove", "bpm": 132, "drops": []}
  ]
}
```

- **`file`:** relative to `audio_dir`, or absolute.
- **`start`, `drops`:** seconds or `m:ss`, in the track's own time.
- **Formats:** WAV, AIFF, FLAC, MP3 and OGG (via `soundfile`). M4A/AAC isn't supported; export those
  to WAV or FLAC.

## What the report measures

**Analyzer** (`lc::AudioAnalyzer`, shared by every effect), per segment:

| Column | Meaning |
|---|---|
| kicks | active beats: beats of the grid where the low end hits (breakdowns don't count) |
| offb, hits | bass hits outside the lock slice (below); all bass hits the analyzer reported |
| prec, recall, F1 | hits in the lock slice that match an active beat / all hits; active beats that got one; their balance |
| phase | where in the beat the hits lock, in ms after the grid's beat (the middle of the 70 ms slice holding the most hits) |
| ons/s, offgrid | onsets per second, and the share not within 70 ms of an 8th note: a twitchiness measure |
| bass / level p5/p50/p95 | spread of the feature values: a narrow spread high up means a dense mix looks flat |

**Effects**, defaults, with tempo effects set to each segment's BPM:

| Column | Meaning |
|---|---|
| bright | mean brightness (each LED's brightest channel, 0-1) |
| contrast | 90th minus 10th percentile of whole-ceiling brightness over time |
| dark, pinned | share of frames nearly black; share of LED values at full |
| jitter | mean frame-to-frame change per LED relative to brightness: flicker |
| beat | best correlation of brightness with the reference kicks (0-200 ms lag) |
| spread | how much mean brightness varies between segments: inconsistency across tracks |

The flags (`often dark`, `pinned at full`, `flat`, `jittery`, `ignores kicks`, `inconsistent across
tracks`) are rough hints, not verdicts. Scrolling and ambient effects aren't meant to follow kicks.

## Known limits

- **The chain is `sim/dsp.py`,** the numpy port of the Visualizer, fed the digital file. The Teensy
  adds the analog front end, ADC noise and whatever volume the DJ mixer sends. Spot-check a finished
  tuning with `--source teensy` or a Teensy recording.
- **Scoring is against the beat grid, not individual kicks.** The reference kick detector (low-band
  amplitude jumps) passes `selftest` (56/56 kicks, worst timing error 8.7 ms on a generated track) but
  misses many distorted hard dance kicks and catches off-beat bass. The grid is fitted to the kicks it
  does find, which holds the tempo well but can put a track's phase tens of ms off (one track in the
  first hard dance set came out ~90 ms early). So hits are judged by how tightly they lock to *one*
  point in the beat, and `phase` is only an absolute latency where the grid is right. On the generated
  track the analyzer's hits land 29-35 ms after the kick.
- **Active beats in breakdowns and transitions are ambiguous,** so low F1 there says less than in
  driving sections.
- **The report runs at the audio rate (86 frames/s),** not the LED rate, to stay quick.

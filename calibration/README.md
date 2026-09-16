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

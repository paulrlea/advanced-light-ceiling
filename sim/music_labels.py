"""Reference labels for a whole track: where the kicks, snares/claps, hats and bass notes are, the
beat grid, and the track's sections. Offline and non-causal, from the stems separate_stems.py writes.

Why stems: in a full mix a kick shares the low end with the bass line, and a clap shares the mids
with vocals and synths. In the drum stem they don't, so plain band envelopes are enough:

- kick         a jump in the drum stem's low end (30-150 Hz). A click-less low thump right behind a
               kick (the "rumble" a 16th later) is kept but marked weak, so detectors are neither
               asked to find it nor blamed for finding it;
- snare        (snares and claps) a jump in its mids (1-4 kHz) that is still there 35-90 ms later.
               A kick's click and a closed hat also reach the mids, but are gone by then;
- hat          a jump in its top end (8-16 kHz) that is still there 15-40 ms later (a kick's click
               is bright too, but over in 5 ms). On top of a snare it is marked weak: a clap's own
               top end looks the same;
- bass         a jump in the bass stem's low end (30-250 Hz): a bass note with a hard attack, the
               thing a kick detector confuses with a kick.

Each track sets its own thresholds: drum sounds in dance music are samples, so hit strengths form
tight clusters with a wide gap between "a hit" and "bleed or a ghost note" (`split_threshold`).

Times are seconds from the first sample of the file. `music_profile.py selftest` measures the timing
error of these labels on a generated track; its `plot` and `audition` are for checking real ones.
"""

import numpy as np

HOP = 128              # envelope hop in samples: 344.5 frames/s (2.9 ms) at 44.1 kHz
N_FFT = 1024           # 23 ms window, 43 Hz bins
CLASSES = ("kick", "snare", "hat", "bass")
DRUM_CLASSES = ("kick", "snare", "hat")
BANDS_HZ = {"kick": (30.0, 150.0), "snare": (1000.0, 4000.0), "hat": (8000.0, 16000.0), "bass": (30.0, 250.0)}
KICK_CLICK_HZ = (200.0, 2000.0)
THUMP_CLICK = 0.35     # a low hit with under this much of the track's usual kick click is a thump
THUMP_AFTER_S = 0.2    # ... that comes this soon after a kick
SAME_HIT_S = 0.03      # a hat this close to a snare may be the snare's own top end
WEAK = 0.4             # strength given to hits that are real but not the class's main sound
MERGE_S = 0.06         # flux peaks closer than this are one hit (a kick's click and its body)
FLUX_FRAMES = 3        # a rise is measured over ~9 ms
SUSTAIN_S = {"snare": (0.035, 0.09), "hat": (0.015, 0.04)}   # these still sound this long after their onset
GHOSTS = ("kick", "hat", "bass")   # classes whose hits under the track's threshold are kept, marked weak
MIN_STRENGTH = {"kick": 0.1, "snare": 0.15, "hat": 0.1, "bass": 0.15}  # of the band's loudest moments
QUIET_STEM = 0.03      # a stem band this far below the mix's holds nothing of that kind

# A hit shows in the flux once it is inside the analysis window, so a flux peak sits a fixed time
# from the true onset. Measured by `music_profile.py selftest` (which fails if these drift) and removed.
ONSET_BIAS_S = {"kick": 0.003, "snare": 0.001, "hat": 0.001, "bass": 0.0035}

GROOVE_MIN_BEATS = 16  # a drop is this many beats of kicks ...
BREAK_MIN_BEATS = 16   # ... after this many without
BUILD_BEATS = 16       # the stretch before a drop counted as its build


def stft_bands(mono, fs, edges_hz, n_fft=N_FFT, hop=HOP, chunk=4096):
    """Band power (frames, bands); frame k is centred on sample k * hop."""
    pad = n_fft // 2
    x = np.concatenate([np.zeros(pad, np.float32), mono.astype(np.float32), np.zeros(pad, np.float32)])
    count = 1 + (len(x) - n_fft) // hop
    window = np.hanning(n_fft).astype(np.float32)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / fs)
    at = np.searchsorted(freqs, edges_hz)
    out = np.empty((count, len(edges_hz) - 1), np.float32)
    for s in range(0, count, chunk):
        e = min(count, s + chunk)
        idx = np.arange(n_fft)[None, :] + hop * np.arange(s, e)[:, None]
        power = np.abs(np.fft.rfft(x[idx] * window, axis=1)) ** 2
        cum = np.concatenate([np.zeros((e - s, 1), np.float32), np.cumsum(power, axis=1)], axis=1)
        out[s:e] = cum[:, at[1:]] - cum[:, at[:-1]]
    return out


def split_threshold(values, floor):
    """The strength that separates a track's real hits from bleed and ghost notes.

    Otsu's threshold on the log strengths, held between 25% and 60% of a typical strong hit: when
    every hit is equally strong there is no second cluster, and Otsu alone would cut the only one
    in half. Never below `floor`."""
    values = np.asarray(values, float)
    values = values[values > 0.25 * floor]
    if len(values) < 8:
        return floor
    strong = np.percentile(values, 90)
    hist, edges = np.histogram(np.log(values), bins=40)
    centres = 0.5 * (edges[:-1] + edges[1:])
    best, cut = -1.0, np.log(0.4 * strong)
    for k in range(1, len(hist)):
        w0, w1 = hist[:k].sum(), hist[k:].sum()
        if w0 == 0 or w1 == 0:
            continue
        m0 = (hist[:k] * centres[:k]).sum() / w0
        m1 = (hist[k:] * centres[k:]).sum() / w1
        score = w0 * w1 * (m0 - m1) ** 2
        if score > best:
            best, cut = score, edges[k]
    return float(max(floor, np.clip(np.exp(cut), 0.25 * strong, 0.6 * strong)))


def flux_peaks(amp, rate, floor=0.03):
    """(frame indices, rises) at the local maxima of an amplitude envelope's rise."""
    flux = np.zeros_like(amp)
    flux[FLUX_FRAMES:] = np.maximum(amp[FLUX_FRAMES:] - amp[:-FLUX_FRAMES], 0.0)
    w = max(1, int(MERGE_S * rate))
    padded = np.pad(flux, w, mode="constant")
    local_max = np.lib.stride_tricks.sliding_window_view(padded, 2 * w + 1).max(axis=1)
    idx = np.nonzero((flux >= local_max) & (flux > floor))[0]
    if len(idx) > 1:  # a flat top gives a run of equal values: keep the first
        idx = idx[np.concatenate([[True], np.diff(idx) > w])]
    return idx, flux[idx]


def window_mean(x, idx, lo, hi):
    """Mean of x[i + lo : i + hi] for each i in idx."""
    cum = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])
    a = np.clip(idx + lo, 0, len(x))
    b = np.clip(idx + hi, 0, len(x))
    return (cum[b] - cum[a]) / np.maximum(b - a, 1)


def band_events(name, stem_power, mix_power, edges, rate):
    """One class's hits from its stem: dict(t, strength, threshold, present, candidates)."""
    lo, hi = (edges.index(f) for f in BANDS_HZ[name])
    amp = np.sqrt(stem_power[:, lo:hi].sum(axis=1))
    mix_amp = np.sqrt(mix_power[:, lo:hi].sum(axis=1))
    scale = np.percentile(amp, 99.5)
    none = dict(t=np.zeros(0), strength=np.zeros(0), threshold=float("nan"), present=False, candidates=0)
    if scale <= QUIET_STEM * np.percentile(mix_amp, 99.5) or scale <= 0:
        return none
    amp = amp / scale
    idx, rise = flux_peaks(amp, rate)
    keep = (idx > int(0.05 * rate)) & (idx < len(amp) - int(0.12 * rate))
    idx, rise = idx[keep], rise[keep]
    if name in SUSTAIN_S:
        lo_s, hi_s = SUSTAIN_S[name]
        before = window_mean(amp, idx, -int(0.03 * rate), -int(0.01 * rate))
        measure = window_mean(amp, idx, int(lo_s * rate), int(hi_s * rate)) - before
    else:
        measure = rise
    threshold = split_threshold(measure, MIN_STRENGTH[name])
    solid = measure > threshold
    if solid.sum() < 4:
        return dict(none, present=True, candidates=int(len(idx)))
    # Quieter hits of the same kind (ghost notes, a kick's rumble) are real but not what a detector
    # is for: they stay in, marked weak. Not for snares, where "quieter" means a hat or a kick's click.
    hit = solid | ((measure > 0.5 * threshold) if name in GHOSTS else False)
    strength = measure[hit] / np.percentile(measure[solid], 75)
    strength = np.where(solid[hit], strength, np.minimum(strength, WEAK))
    if name == "kick":
        lo, hi = (edges.index(f) for f in KICK_CLICK_HZ)
        click_amp = np.sqrt(stem_power[:, lo:hi].sum(axis=1))
        click_amp /= np.percentile(click_amp, 99.5) + 1e-12
        rise = np.zeros_like(click_amp)
        rise[FLUX_FRAMES:] = np.maximum(click_amp[FLUX_FRAMES:] - click_amp[:-FLUX_FRAMES], 0.0)
        w = int(0.018 * rate)
        click = np.array([rise[i - w:i + w + 1].max() for i in idx[hit]])
        # A thump has far less click than the track's kicks and comes right behind one. Far less,
        # because a track's clicks vary by a factor of two; right behind a kick, because some tracks
        # drop the click from real kicks (a second, softer kick sample on some beats).
        soft = click < THUMP_CLICK * np.percentile(click[solid[hit]], 75)
        times = idx[hit] / rate
        behind = np.concatenate([[False], (np.diff(times) < THUMP_AFTER_S) & ~soft[:-1] & solid[hit][:-1]])
        thump = soft & behind
        strength = np.where(thump, np.minimum(strength, WEAK), strength)
    return dict(t=idx[hit] / rate - ONSET_BIAS_S[name], strength=strength.astype(np.float32),
                threshold=float(threshold), present=True, candidates=int(len(idx)))


# ------------------------------------------------------------------------------------- beat grid
def analysis_edges():
    """One set of band edges for everything: 24 log bands plus each class's own edges."""
    log_edges = 30.0 * (16000.0 / 30.0) ** (np.arange(25) / 24)
    own = [f for band in BANDS_HZ.values() for f in band] + list(KICK_CLICK_HZ)
    return sorted(set(np.round(log_edges, 1)) | set(own))


def onset_envelope(power):
    """Summed rise of the log band powers: every kind of onset, for the tempo estimate."""
    logp = np.log1p(1000.0 * power / (np.percentile(power, 99.9) + 1e-12))
    env = np.zeros(len(logp), np.float32)
    env[FLUX_FRAMES:] = np.maximum(logp[FLUX_FRAMES:] - logp[:-FLUX_FRAMES], 0).sum(axis=1)
    return env


def comb_score(env, rate, bpm, bins=96):
    """(share of the envelope in the best slice of the beat, that slice's time in the beat)."""
    period = 60.0 / bpm
    phase = ((np.arange(len(env)) / rate % period) / period * bins).astype(int) % bins
    hist = np.bincount(phase, weights=env, minlength=bins)
    k = int(np.argmax(hist))
    return hist[k] / (hist.sum() + 1e-12), k / bins * period


def estimate_tempo(env, rate, low=85.0, high=180.0):
    """BPM of a constant-tempo track to ~0.001: autocorrelation, then the tempo near it whose beat
    grid gathers the most of the envelope into one slice of the beat over the whole track."""
    x = env - env.mean()
    n = 1 << int(np.ceil(np.log2(2 * len(x))))
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, n)) ** 2)[1:len(x)]
    bpms = 60.0 * rate / np.arange(1, len(ac) + 1)
    ok = (bpms > low) & (bpms < high)
    prior = np.exp(-0.5 * (np.log2(bpms / 126.0) / 0.5) ** 2)  # an octave is ambiguous: prefer club tempos
    bpm = float(bpms[int(np.argmax(np.where(ok, ac * prior, -np.inf)))])
    for span, step in ((1.5, 0.02), (0.03, 0.001)):
        candidates = np.arange(bpm - span, bpm + span, step)
        bpm = float(candidates[int(np.argmax([comb_score(env, rate, c)[0] for c in candidates]))])
    return bpm, comb_score(env, rate, bpm)[1]


def beat_grid(env, rate, kicks, duration):
    """dict(bpm, beats, drift_ms, locked): a constant-tempo grid with its beats on the kicks.

    `drift_ms` is how far the kicks wander from that grid over the track (32-beat windows); small
    wander is followed. `locked` is the share of kicks within 35 ms of a beat: low means the track
    isn't four-on-the-floor or changes tempo, so positions in the bar mean little for it."""
    bpm, phase = estimate_tempo(env, rate)
    period = 60.0 / bpm
    offset = lambda t, ph: (t - ph + period / 2) % period - period / 2  # noqa: E731
    if len(kicks) >= 16:
        # The kicks' own position in the beat: the fullest 10 ms slice, then the mean around it.
        hist = np.bincount(((kicks % period) / period * 96).astype(int) % 96, minlength=96).astype(float)
        hist = hist + np.roll(hist, 1) + np.roll(hist, -1)
        phase = (int(np.argmax(hist)) + 0.5) / 96 * period
        near = offset(kicks, phase)
        phase += float(np.mean(near[np.abs(near) < 0.03])) if np.any(np.abs(near) < 0.03) else 0.0
    beats = np.arange(phase % period, duration, period)
    drift = np.zeros(len(beats))
    if len(kicks) >= 16:
        near = offset(kicks, phase)
        on = np.abs(near) < 0.06
        block = 32
        centres, values = [], []
        for s in range(0, len(beats), block):
            in_block = on & (kicks >= beats[s] - period / 2) & (kicks < beats[min(s + block, len(beats)) - 1] + period / 2)
            if in_block.sum() >= 8:
                centres.append(beats[min(s + block // 2, len(beats) - 1)])
                values.append(float(np.median(near[in_block])))
        if len(centres) >= 2:
            drift = np.interp(beats, centres, values)
        elif centres:
            drift[:] = values[0]
        beats = beats + drift
        k = np.searchsorted(beats, kicks)
        after = np.abs(kicks - beats[np.clip(k, 0, len(beats) - 1)])
        before = np.abs(kicks - beats[np.clip(k - 1, 0, len(beats) - 1)])
        locked = float(np.mean(np.minimum(after, before) < 0.035))
    else:
        locked = float("nan")
    return dict(bpm=bpm, beats=beats, drift_ms=float(1000 * np.abs(drift).max()), locked=locked)


# -------------------------------------------------------------------------------------- sections
def runs(mask):
    """[(start, stop)] of each run of True."""
    edges = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0]))


def sections(beats, kicks):
    """Per beat: is the kick playing? Then the track's grooves, breaks, builds and drops.

    Returns dict(kick_on (per beat), sections [(first beat, stop beat, kind)], drops (times)).
    kinds: `groove` (kicks running), `break` (8+ beats without), `build` (the last 16 beats of a
    16+ beat break that ends in 16+ beats of groove; the `drop` is where that groove starts)."""
    if len(beats) < 8:
        return dict(kick_on=np.zeros(len(beats), bool), sections=[], drops=np.zeros(0))
    period = float(np.median(np.diff(beats)))
    counts = np.histogram(kicks, bins=np.concatenate([beats - 0.25 * period, [beats[-1] + 0.75 * period]]))[0]
    has_kick = counts > 0
    density = np.convolve(has_kick, np.ones(4) / 4, mode="same")
    kick_on = density >= 0.5
    for a, b in runs(~kick_on):          # a pause shorter than 8 beats is a fill, not a break
        if b - a < 8:
            kick_on[a:b] = True
    for a, b in runs(kick_on):           # and a few stray kicks in a break aren't a groove
        if b - a < 8:
            kick_on[a:b] = False
    out, drops = [], []
    grooves = runs(kick_on)
    for a, b in runs(~kick_on):
        followed = next((g for g in grooves if g[0] == b), None)
        if b - a >= BREAK_MIN_BEATS and followed and followed[1] - followed[0] >= GROOVE_MIN_BEATS:
            out.append((a, b - BUILD_BEATS, "break"))
            out.append((b - BUILD_BEATS, b, "build"))
            first = kicks[kicks >= beats[b] - 0.25 * period]
            drops.append(float(first[0]) if len(first) else float(beats[b]))
        else:
            out.append((a, b, "break"))
    out += [(a, b, "groove") for a, b in grooves]
    out = sorted((int(a), int(b), kind) for a, b, kind in out if b > a)
    return dict(kick_on=kick_on, sections=out, drops=np.array(drops))


def bar_phase(beats, snares, section_list):
    """(index mod 4 of the bar's first beat, how it was decided). Sections start on a downbeat;
    failing that, snares and claps sit on beats 2 and 4."""
    starts = [a for a, b, kind in section_list if kind == "groove" and a > 0]
    if len(starts) >= 2:
        votes = np.bincount(np.array(starts) % 4, minlength=4)
        if votes.max() > 0.5 * votes.sum():
            return int(np.argmax(votes)), "sections"
    if len(snares) >= 16 and len(beats) > 8:
        period = float(np.median(np.diff(beats)))
        k = np.clip(np.searchsorted(beats, snares + period / 2) - 1, 0, len(beats) - 1)
        on = np.abs(snares - beats[k]) < 0.06
        votes = np.bincount(k[on] % 2, minlength=2)
        if votes.max() > 0.75 * max(votes.sum(), 1):
            return int((np.argmax(votes) + 1) % 2), "backbeat (bar or half bar)"
    return 0, "unknown"


# ------------------------------------------------------------------------------------------ label
def label_track(mix, stems, fs):
    """mix: mono samples; stems: dict(drums, bass, vocals) of mono samples at the same rate.

    Returns dict(events {class: dict(t, strength, ...)}, grid, sections, bar_phase, duration)."""
    rate = fs / HOP
    edges = analysis_edges()
    mix_power = stft_bands(mix, fs, np.array(edges))
    drum_power = stft_bands(stems["drums"], fs, np.array(edges))
    bass_power = stft_bands(stems["bass"], fs, np.array(edges))
    n = min(len(mix_power), len(drum_power), len(bass_power))
    events = {name: band_events(name, drum_power[:n], mix_power[:n], edges, rate) for name in DRUM_CLASSES}
    events["bass"] = band_events("bass", bass_power[:n], mix_power[:n], edges, rate)
    # A clap is bright enough to pass for a hat, and a hat may well be playing under it: no telling
    # which, so a hat on top of a snare is optional.
    hats, snares = events["hat"], events["snare"]["t"]
    if len(hats["t"]) and len(snares):
        k = np.clip(np.searchsorted(snares, hats["t"]), 1, len(snares) - 1) if len(snares) > 1 else np.zeros(len(hats["t"]), int)
        nearest = np.minimum(np.abs(hats["t"] - snares[k]), np.abs(hats["t"] - snares[k - 1]))
        hats["strength"] = np.where(nearest < SAME_HIT_S, np.minimum(hats["strength"], WEAK), hats["strength"]).astype(np.float32)

    duration = len(mix) / fs
    strong_kicks = events["kick"]["t"][events["kick"]["strength"] > 0.6]
    drums_quiet = np.sqrt(np.mean(stems["drums"] ** 2)) < 0.05 * np.sqrt(np.mean(mix ** 2))
    env = onset_envelope(mix_power if drums_quiet else drum_power)
    grid = beat_grid(env, rate, strong_kicks, duration)
    parts = sections(grid["beats"], strong_kicks)
    phase, how = bar_phase(grid["beats"], events["snare"]["t"], parts["sections"])
    return dict(events=events, grid=grid, sections=parts, bar_phase=phase, bar_phase_from=how, duration=duration)

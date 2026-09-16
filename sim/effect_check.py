"""Headless checks for an effect: renders it through the same DLL as the simulator, no window.

  python sim/effect_check.py --list
  python sim/effect_check.py Pulse
  python sim/effect_check.py "Bass ripple" --layout sim/layouts/20m_spread_10x2m_30cm.json --set threshold=0.3

Audio always arrives at the Teensy's 86 frames/s; LED frames run on their own clock (lc::Show),
at 250 frames/s (5 data outputs) unless noted:
  silence        3 s of zero bands (what the Teensy and PC sources send in true silence)
  music          8 s of the simulator's synthetic 120 BPM track
  after music    silence straight after the music: how long until every LED is dark
  LED rate       the music at 55 / 86 / 250 LED frames/s (1 output, the audio rate, 5 outputs):
                 brightness, onsets and hits should match
  trigger        effects with a pad B8 trigger: the music again, with the pad pressed at 2 s and
                 released at 3 s, compared with the same run untouched
Effects that declare playsInSilence() are expected to glow in silence instead of going dark.
Also prints render time per frame on this PC (the Teensy is several times slower).

Checks are reported as PASS / WARN; a WARN can be intentional (e.g. a floor glow in silence).
Exits non-zero only if the build fails or the effect/parameter names are wrong.
"""

import argparse
import sys
import time

import numpy as np

import layout as layouts
import native
from sources import NUM_BANDS, SyntheticSource

TEENSY_FPS = 86.2  # audio frames/s
LED_FPS = 250.0    # LED frames/s with the default 5 data outputs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("effect", nargs="?", help="effect name as shown in the simulator menu")
    ap.add_argument("--list", action="store_true", help="list effects and their parameters")
    ap.add_argument("--layout", default=None, help="layout JSON (default: the simulator's default layout)")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="set a parameter (repeatable)")
    ap.add_argument("--palette", default=None, help="global palette, by index or name (default: the boot palette)")
    ap.add_argument("--color-mode", type=int, default=None, help="0 defaults, 1 hold, 2 random, 3 cycle")
    args = ap.parse_args()
    args.layout = args.layout or layouts.default_path()

    native.remove_stale_builds()
    try:
        dll, warnings = native.build()
    except native.BuildError as e:
        print("BUILD FAILED\n" + str(e))
        return 2
    if warnings:
        print("compiler warnings:\n" + warnings)
    engine = native.Engine(dll)
    try:
        return run(engine, args)
    finally:
        engine.close()


def run(engine, args):
    lay = layouts.load(args.layout)
    engine.set_grid(layouts.grid_config(lay))  # note: set_grid and select_effect call the effect's begin()
    names = [name for name, _ in engine.effects()]

    if args.list or not args.effect:
        for k, name in enumerate(names):
            engine.select_effect(k)
            params = ", ".join(f"{p['name']}={p['value']:g}" for p in engine.params())
            print(f"{k}: {name}  ({params})")
        return 0
    if args.effect not in names:
        print(f"unknown effect '{args.effect}'. Effects: {', '.join(names)}")
        return 2
    index = names.index(args.effect)
    extras = engine.effect_extras()[index]
    palette_names = [name for name, _ in engine.palettes()]
    if args.color_mode is not None:
        engine.set_color_mode(args.color_mode)
    engine.select_effect(index)
    if args.palette is not None:
        chosen = int(args.palette) if args.palette.isdigit() else next(
            (k for k, n in enumerate(palette_names) if n.lower() == args.palette.lower()), None)
        if chosen is None or not 0 <= chosen < len(palette_names):
            print(f"unknown palette '{args.palette}'. Palettes: {', '.join(palette_names)}")
            return 2
        engine.set_palette(chosen)

    overrides = {}
    for item in args.set:
        name, _, value = item.partition("=")
        overrides[name.strip()] = float(value)
    by_name = {p["name"]: k for k, p in enumerate(engine.params())}
    for name, value in overrides.items():
        if name not in by_name:
            print(f"unknown parameter '{name}'. Parameters: {', '.join(by_name)}")
            return 2
        engine.set_param(by_name[name], value)
    param_text = ", ".join(f"{p['name']}={p['value']:g}" for p in engine.params())

    watts_per_led = lay["watts_per_led"]
    silent = np.zeros(NUM_BANDS, np.float32)

    def simulate(seconds, fps, bands, t_start=0.0, trigger=None, frames=None):
        """Render `seconds` of LED frames at `fps`, with audio frames pushed at the Teensy's rate as
        they fall due. Columns per LED frame: LEDs with any light, LEDs above 10%, mean brightness
        0-1 (each LED's brightest channel), watts, onset flag, bass-hit flag. `trigger` is (press_s,
        release_s) for the pad B8 trigger; `frames` collects a copy of every LED frame."""
        dt = 1.0 / fps
        audio_dt = 1.0 / TEENSY_FPS
        next_audio = t_start
        rows = []
        for k in range(int(round(seconds * fps))):
            t = t_start + k * dt
            while next_audio <= t + 1e-9:
                left, right, ref = bands(next_audio)
                engine.push_audio(audio_dt, left, right, ref)
                next_audio += audio_dt
            if trigger and trigger[0] <= t < trigger[0] + dt:
                engine.set_trigger(True, 1.0)
            if trigger and trigger[1] <= t < trigger[1] + dt:
                engine.set_trigger(False)
            rgb = engine.render_frame(t, dt, 1.0)
            if frames is not None:
                frames.append(rgb.copy())
            f = engine.features()
            peak = rgb.max(axis=1)
            watts = float(rgb.sum()) / (3 * 255) * watts_per_led
            rows.append((np.count_nonzero(peak), np.count_nonzero(peak > 25), peak.mean() / 255.0, watts,
                         f["onset"], f["bass_hit"]))
        return np.array(rows, dtype=float)

    def fresh():
        engine.select_effect(index)  # begin(): resets effect state
        for name, value in overrides.items():
            engine.set_param(by_name[name], value)
        simulate(1.0, TEENSY_FPS, lambda t: (silent, silent, -40.0), t_start=-100)  # settle the audio analyzer

    def row(label, data, seconds):
        bright, level, watts = data[:, 1], 100 * data[:, 2], data[:, 3]
        return (f"{label:16s} {level.mean():5.1f} / {level.max():<5.1f}  {bright.mean():5.0f} / {bright.max():<4.0f}  "
                f"{watts.mean():5.1f} / {watts.max():<5.1f}  {data[:, 4].sum() / seconds:6.1f}  {data[:, 5].sum() / seconds:6.1f}")

    print(f"Effect '{args.effect}' on {lay['name']} ({engine.led_count} LEDs)")
    print(f"params: {param_text}")
    color = engine.color()
    print(f"palette: {palette_names[color['active']]}" + (" (signature)" if extras["signature_palette"] >= 0 else "")
          + (f"; trigger: {extras['trigger']}" if extras["trigger"] else "; no trigger")
          + ("; plays in silence" if extras["plays_in_silence"] else ""))
    print(f"\n{'':16s} {'brightness %':13s} {'LEDs >10%':12s} {'power W':13s} {'onsets':>6s}  {'bass':>6s}")
    print(f"{'scenario':16s} {'avg / max':13s} {'avg / max':12s} {'avg / peak':13s} {'per s':>6s}  {'hits/s':>6s}")

    fresh()
    quiet = simulate(3.0, LED_FPS, lambda t: (silent, silent, -40.0))
    print(row("silence 3 s", quiet, 3.0))

    fresh()
    music = SyntheticSource()
    loud = simulate(8.0, LED_FPS, music.frame)
    print(row("music 8 s", loud, 8.0))
    after = simulate(3.0, LED_FPS, lambda t: (silent, silent, -40.0), t_start=8.0)
    dark = np.nonzero(after[:, 0] == 0)[0]
    first_dark = dark[0] / LED_FPS if len(dark) else None
    stays_dark = len(dark) and np.all(after[dark[0]:, 0] == 0)
    print(f"{'after music':16s} " + (f"completely dark {first_dark:.2f} s after the music stops" if stays_dark else
                                     f"{after[-1, 0]:.0f} LEDs still have some light after 3 s of silence"))

    sweep = {}
    for fps in (55.0, TEENSY_FPS, LED_FPS):
        fresh()
        data = simulate(8.0, fps, SyntheticSource().frame)
        sweep[fps] = data
        print(row(f"music @{fps:.0f} LED/s", data, 8.0))

    fresh()
    left, right, ref = SyntheticSource().frame(1.0)
    started = time.perf_counter()
    for k in range(400):
        engine.render(1.0 + k / LED_FPS, 1 / LED_FPS, left, right, ref, 1.0)
    micros = (time.perf_counter() - started) / 400 * 1e6
    print(f"\nrender time: {micros:.0f} us/frame on this PC (audio analysis included)")

    trigger_change = None
    if extras["trigger"]:
        plain, pressed = [], []
        fresh()
        simulate(5.0, LED_FPS, SyntheticSource().frame, frames=plain)
        fresh()
        data = simulate(5.0, LED_FPS, SyntheticSource().frame, trigger=(2.0, 3.0), frames=pressed)
        print(row("trigger @2-3 s", data, 5.0))
        start, stop = int(2.0 * LED_FPS), int(3.5 * LED_FPS)
        changed = np.array([np.count_nonzero(np.abs(a.astype(int) - b.astype(int)).max(axis=1) > 25)
                            for a, b in zip(plain[start:stop], pressed[start:stop])])
        before = max(int(np.abs(a.astype(int) - b.astype(int)).max()) for a, b in zip(plain[:start], pressed[:start]))
        trigger_change = (int(changed.max()), before)
        print(f"{'':16s} pressing '{extras['trigger']}' changes up to {changed.max()} LEDs by more than 10% "
              f"within 1.5 s (difference before the press: {before})")

    if extras["plays_in_silence"]:
        checks = [
            ("glows in silence (plays in silence)", quiet[:, 1].max() > 0, "nothing above 10% in silence"),
            ("lights up with music", loud[:, 1].max() > 0, "no LED goes above 10% during music"),
        ]
    else:
        checks = [
            ("dark in silence", quiet[:, 0].max() == 0,
             f"{quiet[:, 0].max():.0f} LEDs have some light in silence, mean brightness {100 * quiet[:, 2].mean():.1f}% "
             "(fine if intentional, e.g. a floor glow)"),
            ("lights up with music", loud[:, 1].max() > 0, "no LED goes above 10% during music"),
            ("dark within 3 s after music", bool(stays_dark), "still some light 3 s after the music stopped"),
        ]
    if trigger_change is not None:
        # Before the press both runs should match; allow 2/255 for the audio analyzer's state carrying
        # over between runs, which can nudge an audio-scaled brightness by a rounding step.
        checks.append(("trigger changes the ceiling", trigger_change[0] >= 10 and trigger_change[1] <= 2,
                       f"{trigger_change[0]} LEDs changed by >10% after the press; "
                       f"difference {trigger_change[1]} before it (should be at most 2)"))
    peak_watts = max(loud[:, 3].max(), quiet[:, 3].max())
    full_white = engine.led_count * watts_per_led
    checks.append(("peak power under 80% of full white", peak_watts < 0.8 * full_white,
                   f"peak {peak_watts:.0f} W of {full_white:.0f} W at full white"))
    level_by_fps = [sweep[f][:, 2].mean() for f in sweep]
    spread = (max(level_by_fps) - min(level_by_fps)) / max(max(level_by_fps), 1e-9)
    checks.append(("similar at 55/86/250 LED frames/s", spread < 0.25,
                   f"mean brightness varies {100 * spread:.0f}% across LED frame rates "
                   "(something scales with frames instead of ctx.dtS; see the guide)"))
    onsets = [sweep[f][:, 4].sum() for f in sweep]
    hits = [sweep[f][:, 5].sum() for f in sweep]
    checks.append(("same onsets and bass hits at every LED rate",
                   max(onsets) - min(onsets) <= 1 and max(hits) - min(hits) <= 1,
                   f"onsets {onsets}, bass hits {hits} at 55/86/250 LED frames/s"))
    print()
    for label, ok, problem in checks:
        print(f"[{'PASS' if ok else 'WARN'}] {label}" + ("" if ok else f": {problem}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

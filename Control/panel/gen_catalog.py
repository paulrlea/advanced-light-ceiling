"""Write Control/effect_catalog.json from the effects library and the Visualizer's tuning table.

The panel needs to know what it can control before the Teensy can describe itself (the `list`
command in PANEL_PLAN.md). This dumps the effect list and every effect's parameters straight from
the effects library, via the simulator's DLL, so the catalog can't drift from the code.

Run on the PC after changing effects:  python Control/panel/gen_catalog.py
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sim"))

import native  # noqa: E402  (needs the sim path above)
import render  # noqa: E402
import sources  # noqa: E402

# The Visualizer's runtime tuning (README -> Tuning parameters). Replaced by the Teensy's own
# `list` reply once that exists.
SOUND_PARAMS = [
    dict(name="range", description="Loudness span from dark to full", min=6, max=80, default=30,
         step=1, unit="dB"),
    dict(name="gamma", description="Contrast curve (1 = linear in dB)", min=0.25, max=6,
         default=1.5, step=0.05, unit=""),
    dict(name="attack", description="How fast bars rise", min=1, max=500, default=10, step=1,
         unit="ms"),
    dict(name="release", description="How fast bars fall", min=12, max=2000, default=120, step=1,
         unit="ms"),
    dict(name="norm", description="Even out bands (tame constant bass, lift quiet bands)", min=0,
         max=1, default=0, step=1, unit=""),
    dict(name="normtime", description="Averaging window for norm", min=0.5, max=60, default=4,
         step=0.5, unit="s"),
]

GLOBAL_PARAMS = [
    dict(name="brightness", description="Master brightness of the ceiling", min=0, max=1,
         default=1, step=0.01, unit=""),
    # Always on knob K1, whatever page is selected (Control/design/panel_implementation.md).
    dict(name="strobe_bpm", description="Manual strobe rate. K1 is reserved on every page.",
         min=40, max=1000, default=128, step=4, unit="BPM"),
    # Colour (lc::Show). The keys set the palette; the knobs are a fallback. `labels` names each
    # step for the screen. The palette's labels are filled in from the library below.
    dict(name="palette", description="Global palette: black keys multi-colour, white keys one colour",
         min=0, max=25, default=0, step=1, unit=""),
    dict(name="color_mode", description="On effect change: effect defaults, hold, random or cycle",
         min=0, max=3, default=0, step=1, unit="", labels=["defaults", "hold", "random", "cycle"]),
    dict(name="color_cycle_s", description="Cycle mode: seconds per palette",
         min=5, max=600, default=30, step=5, unit="s"),
]
KNOBS_PER_GROUP = 7          # K1 is reserved (Control/panel/model.py KNOBS_PER_PAGE)
TOGGLES_PER_GROUP = 4

# The panel's preview pane: one still frame per effect, rendered here from the real effect so it
# shows what the effect actually looks like, and costs the Potato nothing to draw.
PREVIEW_COLS, PREVIEW_ROWS = 24, 8
PREVIEW_AT_S = 6.0          # far enough in for rings, sparkles and AGC to be established


def preview_grid(engine, source):
    """Render one effect to a PREVIEW_COLS x PREVIEW_ROWS grid of #rrggbb rows."""
    t, dt = 0.0, 1.0 / 86.0
    rgb = None
    while t < PREVIEW_AT_S:                       # run in, so time-based effects look settled
        left, right, ref = source.frame(t)
        rgb = engine.render(t, dt, left, right, ref, 1.0)
        t += dt
    # LED bytes are linear light. A screen needs sRGB, and the preview is a picture of a lit
    # ceiling rather than a photometric record, so lift it to a common exposure first.
    light = rgb.astype("float64").reshape(PREVIEW_ROWS, PREVIEW_COLS, 3) / 255.0
    peak = float(light.max())
    if peak > 0:
        light *= min(4.0, 0.9 / peak)             # cap the lift so a dark effect still reads dark
    screen = render.srgb_encode(light.clip(0, 1))
    return [[f"#{int(r * 255 + 0.5):02x}{int(g * 255 + 0.5):02x}{int(b * 255 + 0.5):02x}"
             for r, g, b in row] for row in screen]


def srgb_hex(linear):
    r, g, b = (int(round(255 * max(0.0, min(1.0, float(c))) ** (1 / 2.2))) for c in linear)
    return f"#{r:02x}{g:02x}{b:02x}"


def main():
    dll, warnings = native.build()
    if warnings:
        print(warnings)
    engine = native.Engine(dll)
    engine.set_grid(dict(strip_count=PREVIEW_ROWS, leds_per_strip=PREVIEW_COLS, pitch_cm=15,
                         spacing_cm=30, origin_x_cm=0, origin_y_cm=0, vertical=False,
                         serpentine=False, outputs=1))
    effects = []
    extras = engine.effect_extras()
    palettes = [dict(index=k, name=name, family=10 <= k < 25, colors=[srgb_hex(c) for c in colors])
                for k, (name, colors) in enumerate(engine.palettes())]
    problems = []
    for index, (name, description) in enumerate(engine.effects()):
        engine.select_effect(index)
        # The DLL hands back float32, so 0.66 arrives as 0.6600000262260437. Round it, or knob
        # values never return exactly to their default.
        params = [dict(name=p["name"], description=p["description"], min=round(p["min"], 6),
                       max=round(p["max"], 6), default=round(p["default"], 6),
                       step=round(p["step"], 6)) for p in engine.params()]
        source = sources.SyntheticSource()
        trigger = extras[index]["trigger"]
        signature = extras[index]["signature_palette"]
        # Pad B8 is the trigger only while it isn't needed for paging, so a trigger effect has to
        # fit one knob group and one set of toggle pads.
        knobs = sum(1 for p in params if not (p["step"] == 1 and p["min"] == 0 and p["max"] == 1))
        toggles = len(params) - knobs
        if trigger and (knobs > KNOBS_PER_GROUP or toggles > TOGGLES_PER_GROUP):
            problems.append(f"{name}: trigger '{trigger}' needs pad B8, but {knobs} knobs / {toggles} "
                            f"toggles need paging (max {KNOBS_PER_GROUP} / {TOGGLES_PER_GROUP})")
        effects.append(dict(index=index, name=name, description=description, params=params,
                            trigger=trigger, signature_palette=signature if signature >= 0 else None,
                            preview=preview_grid(engine, source)))
    catalog_hash = f"{engine.catalog_hash():08x}"
    engine.close()

    catalog = dict(
        generated_from="effects/src/lc + README tuning table",
        # The ceiling reports the same fingerprint in its `hello`; the panel compares them and
        # warns when this file no longer matches what is running (Model.sync_from_device).
        catalog_hash=catalog_hash,
        effects=effects,
        palettes=palettes,
        sound_params=SOUND_PARAMS,
        # The palette knob reaches every palette, including the ones no key chooses (Christmas).
        global_params=[dict(p, max=len(palettes) - 1, labels=[pal["name"] for pal in palettes])
                       if p["name"] == "palette" else p for p in GLOBAL_PARAMS],
    )
    out = ROOT / "Control" / "effect_catalog.json"
    out.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    print(f"{out}: {len(effects)} effects with {PREVIEW_COLS}x{PREVIEW_ROWS} previews, "
          f"{sum(len(e['params']) for e in effects)} effect params, "
          f"{len(SOUND_PARAMS)} sound params, {len(palettes)} palettes")
    for problem in problems:
        print("WARNING " + problem)


if __name__ == "__main__":
    main()

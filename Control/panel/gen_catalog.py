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
]


def main():
    dll, warnings = native.build()
    if warnings:
        print(warnings)
    engine = native.Engine(dll)
    effects = []
    for index, (name, description) in enumerate(engine.effects()):
        engine.select_effect(index)
        # The DLL hands back float32, so 0.66 arrives as 0.6600000262260437. Round it, or knob
        # values never return exactly to their default.
        params = [dict(name=p["name"], description=p["description"], min=round(p["min"], 6),
                       max=round(p["max"], 6), default=round(p["default"], 6),
                       step=round(p["step"], 6)) for p in engine.params()]
        effects.append(dict(index=index, name=name, description=description, params=params))
    engine.close()

    catalog = dict(
        generated_from="effects/src/lc + README tuning table",
        effects=effects,
        sound_params=SOUND_PARAMS,
        global_params=GLOBAL_PARAMS,
    )
    out = ROOT / "Control" / "effect_catalog.json"
    out.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    print(f"{out}: {len(effects)} effects, "
          f"{sum(len(e['params']) for e in effects)} effect params, "
          f"{len(SOUND_PARAMS)} sound params")


if __name__ == "__main__":
    main()

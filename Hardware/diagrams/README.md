# Build-guide diagrams

The figures in [BUILD_GUIDE.md](../../BUILD_GUIDE.md) and [STRIP_ASSEMBLY.md](../STRIP_ASSEMBLY.md)
are generated, so they stay true to the parts and the layout. Everything lands in `img/`, which is
committed; `out/` holds meshes and raw renders and is ignored.

| Figure | Made by | From |
|---|---|---|
| `layout_top.svg`, `strip_side.svg`, `wiring_option_a.svg`, `wiring_option_b.svg` | `svg_diagrams.py` | `sim/layouts/default.json` (strip count, length, spacing, room) |
| `clip_stack.png`, `clip_stack_exploded.png`, `channel_joint_exploded.png`, `crossing_wiring.png`, `parts_lineup.png` | `scenes.py` → `render.py` (Blender) → `annotate.py` | the printed parts in `Hardware/clips/clips.py` |

## Regenerating

From the repo root:

```bash
python Hardware/diagrams/svg_diagrams.py
```

```bash
.venv-cad/Scripts/python.exe Hardware/diagrams/scenes.py
```

- **SVG diagrams:** plain Python, no dependencies, under a second.
- **Renders:** about 30 s. `scenes.py` builds each scene with build123d, runs Blender headless
  (Blender 5.2 at its default install path; set `BLENDER` to override), then labels the renders
  with Pillow.
  - **After changing a printed part in `clips.py`:** rerun `scenes.py` so the renders show it.
  - **`--no-render`:** builds the meshes and `out/scenes.json` only.

## What's modelled and what isn't

- **Real geometry:** the spacer, EMT clip, connector and cable organizer come straight from
  `clips.py`, and so does the channel's outside profile, from `claw_test.py`.
- **Simple stand-ins:** the channel's inside, the strip and LEDs, the diffuser, the screw, the EMT
  strap, the cables and the plug. They show where things go, not their exact shape.
- **Not to scale:** heights in `strip_side.svg`, so the stack is readable.

## Adding or changing a figure

- **Render scenes:** each is a function in `scenes.py` that adds parts with a colour and an
  optional explode offset, then labels and camera views.
  - **Label options:** a side (`left`/`right`) and the views they appear in.
  - **Coordinates:** Blender's, in mm: X across the channel, Y along it (north = +Y), Z up to the
    ceiling.
- **Checking an SVG:** headless Edge or Chrome can rasterize one for a quick look
  (`--headless --screenshot`).

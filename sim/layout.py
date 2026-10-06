"""Room layout files (sim/layouts/*.json) and the design numbers derived from them."""

import json
import math
import pathlib

LAYOUT_DIR = pathlib.Path(__file__).resolve().parent / "layouts"

DEFAULTS = {
    "name": "Untitled layout",
    "room_cm": [366, 366],  # 12 ft x 12 ft
    "strip_count": 8,
    "strip_length_m": 2.5,
    "leds_per_m": 30,
    "spacing_cm": 15.0,
    "axis": "horizontal",  # direction strips run: "horizontal" or "vertical"
    "serpentine": True,  # odd strips wired back the other way
    # Which corner the wiring starts from (lc::GridConfig). Strip 0 is normally the one at the low
    # x (vertical strips) or low y (horizontal) edge, and each strip starts at its low end; these
    # flip that. They only change which LED index sits where, so the Teensy drives the right LEDs.
    "reverse_strips": False,  # strip 0 at the high-x (vertical) / high-y (horizontal) edge
    "reverse_along": False,   # each strip's first LED at its high-y (vertical) / high-x end
    "outputs": 2,  # data lines; whole strips split evenly between them
    "origin_cm": None,  # corner where strip 0 starts; null = centre the strips in the room
    "watts_per_led": 0.3,  # full white; check the strip listing
    "volts": 12.0,
    "diffuser": {"enabled": True, "depth_cm": 8.0, "blur_cm": 1.0},
}

# WS2812-family data (WS2815 uses the same protocol): 24 bits at 800 kHz per LED, then a latch gap.
US_PER_LED = 30.0
LATCH_MS = 0.28


def default_path():
    """The layout the simulator opens with: your own `default.json` if you have saved one
    (the simulator's "Make default" button), otherwise the example panel."""
    saved = LAYOUT_DIR / "default.json"
    return saved if saved.exists() else LAYOUT_DIR / "20m_panel_8x2.5m_15cm.json"


def load(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    layout = json.loads(json.dumps(DEFAULTS))
    diffuser = {**layout["diffuser"], **data.pop("diffuser", {})}
    layout.update(data)
    layout["diffuser"] = diffuser
    return layout


def save(path, layout):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(layout, f, indent=2)
        f.write("\n")


def leds_per_strip(layout):
    return max(1, round(layout["strip_length_m"] * layout["leds_per_m"]))


def pitch_cm(layout):
    return 100.0 / layout["leds_per_m"]


def grid_config(layout):
    """Arguments for Engine.set_grid, with the strips centred in the room unless origin_cm is set."""
    n = leds_per_strip(layout)
    along = n * pitch_cm(layout)
    across = (layout["strip_count"] - 1) * layout["spacing_cm"]
    vertical = layout["axis"] == "vertical"
    extent_x, extent_y = (across, along) if vertical else (along, across)
    if layout.get("origin_cm"):
        ox, oy = layout["origin_cm"]
    else:
        ox = (layout["room_cm"][0] - extent_x) / 2
        oy = (layout["room_cm"][1] - extent_y) / 2
    return dict(strip_count=int(layout["strip_count"]), leds_per_strip=n, pitch_cm=pitch_cm(layout),
                spacing_cm=float(layout["spacing_cm"]), origin_x_cm=ox, origin_y_cm=oy, vertical=vertical,
                serpentine=bool(layout["serpentine"]), outputs=int(layout["outputs"]),
                reverse_strips=bool(layout.get("reverse_strips")), reverse_along=bool(layout.get("reverse_along")))


def data_timing(leds_on_output):
    """Per output: (LED count, ms per update, max updates/s)."""
    rows = []
    for count in leds_on_output:
        ms = count * US_PER_LED / 1000.0 + LATCH_MS
        rows.append((count, ms, 1000.0 / ms if count else math.inf))
    return rows

"""Plain-English names for parameters, as the panel shows them.

Effects name their parameters in snake_case with the unit last (`speed_cm_s`), which is right for
code, presets and the protocol, and wrong for a screen. This maps each name to a label, and reads
the unit off the name's suffix. Labels are short (they sit above a knob) and in sentence case;
the unit is shown under the value, so it never goes in the label.

A parameter missing here still gets a readable label from `humanize`, but panel_check.py fails
until it has a proper one: add new parameters here when you add them to an effect.
"""

LABELS = {
    # Global and sound pages
    "strobe_bpm": "Strobe rate",
    "brightness": "Brightness",
    "palette": "Palette",
    "color_mode": "Colour mode",
    "color_cycle_s": "Colour cycle",
    "range": "Range",
    "gamma": "Gamma",
    "attack": "Attack",
    "release": "Release",
    "norm": "Normalize",
    "normtime": "Normalize window",

    # Shared by several effects
    "level": "Level",
    "speed": "Speed",
    "speed_cm_s": "Speed",
    "glow": "Glow",
    "react": "Reactivity",
    "position": "Palette position",
    "bpm": "Tempo",
    "kick_sync": "Kick sync",
    "rate_per_s": "Rate",
    "burst": "Burst",
    "color_spread": "Colour spread",
    "color_step": "Colour step",
    "reverse": "Reverse",
    "both_ends": "Both ends",
    "fade": "Fade",
    "fade_s": "Fade time",
    "size_cm": "Size",
    "width": "Width",
    "threshold": "Threshold",
    "along_strips": "Along strips",
    "mirror": "Mirror",
    "normalize": "Normalize",

    # Solid / washes
    "spread": "Colour spread",
    "drift": "Colour drift",
    "breathe": "Breathing",
    "breathe_s": "Breath length",

    # Aurora
    "scale_cm": "Fold size",
    "sharpness": "Sharpness",
    "color_drift": "Colour drift",

    # Lava
    "blobs": "Blobs",
    "bass_swell": "Bass swell",
    "edge": "Edge softness",

    # Rainbow flow
    "repeats": "Repeats",
    "angle": "Angle",
    "beat_step": "Beat step",
    "on_beat": "Step on beat",

    # Rain
    "calm_rate": "Calm rate",
    "tail_cm": "Tail length",

    # Fire
    "height": "Flame height",
    "sparking": "Sparking",
    "bass_fuel": "Bass fuel",
    "idle": "Idle size",
    "far_end": "From far end",

    # Pulse
    "base": "Base level",
    "flash": "Flash",
    "flash_decay_s": "Flash decay",
    "color_swing": "Colour swing",
    "edge_fade": "Edge fade",

    # Sparkle
    "paleness": "Paleness",

    # Spectrum bars
    "bands_along_y": "Front to back",
    "color_offset": "Colour offset",
    "color_span": "Colour span",
    "saturation": "Saturation",
    "softness": "Softness",
    "floor": "Floor glow",
    "normalize_time_s": "Normalize window",

    # Waterfall
    "scroll_cm_s": "Scroll speed",
    "contrast": "Contrast",
    "color_by_level": "Colour by level",

    # Stereo collide
    "reach": "Reach",
    "smooth_s": "Smoothing",
    "pulse": "Kick pulse",
    "flare": "Flare",
    "across": "Across strips",

    # Beat tiles
    "tiles_across": "Tiles across",
    "tiles_along": "Tiles along",
    "per_kick": "Tiles per kick",
    "onset_tiles": "Hit tiles",
    "gaps": "Gaps",

    # Bass ripple
    "width_cm": "Ring width",
    "decay_s": "Decay",
    "background": "Background",
    "random_origin": "Random origin",

    # Chase
    "steps_per_beat": "Steps per beat",
    "pattern": "Pattern",
    "tail": "Tail",
    "glide": "Glide",

    # Tunnel
    "rings": "Rings",
    "rings_per_beat": "Rings per beat",
    "thickness": "Thickness",
    "punch": "Punch",
    "round": "Round",
    "outward": "Outward",

    # Build & drop
    "build_s": "Build time",
    "drop_s": "Drop length",
    "sparkle": "Sparkle",
    "idle_level": "Idle level",
    "sensitivity": "Sensitivity",
    "auto_drop": "Auto drop",

    # Kick rush
    "length_cm": "Bar length",
    "tint": "Tint",

    # Bounce roll
    "cross_s": "Crossing time",
    "trail": "Trail",
    "bow": "Bow",
    "glide_s": "Glide",
    "alternate": "Alternate",

    # Tunnel (turn), Spectrum bars (from one end)
    "angle_deg": "Angle",
    "from_end": "From end",

    # Drum kit
    "kick_width": "Kick width",
    "snare_speed_cm_s": "Snare speed",
    "hat_size_cm": "Hat size",
    "hat_zone_cm": "Hat zone",
    "kicks": "Kicks",
    "snares": "Snares",
    "hats": "Hats",

    # Lightning
    "cloud": "Clouds",
    "rumble": "Rumble",
    "branches": "Branches",
    "calm_per_min": "Calm bolts",

    # Vortex
    "arms": "Arms",
    "twist": "Twist",
    "spin": "Spin",
    "zoom": "Zoom",

    # Frequency rings
    "window_bands": "Window",
    "trail_s": "Trail",
    "invert": "Invert",
    "oval": "Oval",
    "low_hz": "Low",
    "high_hz": "High",
    "vocals": "Vocals",

    # Wiring test
    "speed_leds_s": "Speed",
    "tail_leds": "Tail length",
    "show_ends": "Show ends",

    # Kick stack
    "bars": "Bars",
    "fall_s": "Fall time",
    "hold_kicks": "Pulses when full",
    "gap": "Gap",

    # Snake
    "strips_per_beat": "Speed (strips/beat)",
    "kick_push": "Kick push",
    "length_strips": "Length (0 = fill)",
    "tail_fade": "Tail fade",
    "head_glow": "Head glow",
}

# A label that only makes sense for one effect: "Effect name/parameter" -> label.
EFFECT_LABELS = {}

# Unit suffixes, longest first so `_cm_s` wins over `_s`.
UNIT_SUFFIXES = (
    ("_leds_s", "LEDs/s"),
    ("_cm_s", "cm/s"),
    ("_per_min", "/min"),
    ("_per_s", "/s"),
    ("_bands", "bands"),
    ("_deg", "°"),
    ("_bpm", "BPM"),
    ("_leds", "LEDs"),
    ("_cm", "cm"),
    ("_hz", "Hz"),
    ("_s", "s"),
)


def unit_for(name):
    """The unit a parameter's name ends in, or "" (e.g. `decay_s` -> "s")."""
    for suffix, unit in UNIT_SUFFIXES:
        if name.endswith(suffix):
            return unit
    return ""


def humanize(name):
    """A fallback label: the name without its unit suffix, with spaces and a capital."""
    for suffix, _unit in UNIT_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            name = name[: -len(suffix)]
            break
    words = name.replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def label_for(name, effect=None):
    if effect is not None and f"{effect}/{name}" in EFFECT_LABELS:
        return EFFECT_LABELS[f"{effect}/{name}"]
    return LABELS.get(name) or humanize(name)


def missing(names):
    """Parameter names with no hand-written label (they would fall back to `humanize`)."""
    return sorted({n for n in names if n not in LABELS})

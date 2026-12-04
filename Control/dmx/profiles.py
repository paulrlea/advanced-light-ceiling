"""Fixture profiles: what each kind of fixture is and how many DMX channels it takes.

A fixture in the patch names one of these by `kind` and gets a start address. Everything else
(channel counts, which renderer drives it, setup fields) comes from here, so adding a fixture type
is one entry instead of edits across config, engine, runtime and UI.

Roles:
  color    an RGB light that follows the ceiling, pulses on kicks and joins the chase
  scanner  a moving-mirror light with pan/tilt (Roboscan 518 Mode 3)
  laser    a DMX laser projector (KeoBin 16-channel)
"""

# `layout` lists what each channel carries, in order, for colour fixtures:
#   dim = master dimmer, r/g/b/w = colour, then any fixed per-fixture values by field name.
PROFILES = {
    "par": dict(label="RGB PAR, 7 channels", channels=7, role="color",
                layout=("dim", "r", "g", "b", "strobe_off", "manual", "speed_off"),
                fields=dict(strobe_off=0, manual=0, speed_off=0)),
    "rgb3": dict(label="RGB, 3 channels", channels=3, role="color",
                 layout=("r", "g", "b"), fields={}),
    "drgb4": dict(label="Dimmer + RGB, 4 channels", channels=4, role="color",
                  layout=("dim", "r", "g", "b"), fields={}),
    "rgbw4": dict(label="RGBW, 4 channels", channels=4, role="color",
                  layout=("r", "g", "b", "w"), fields={}),
    "drgbw5": dict(label="Dimmer + RGBW, 5 channels", channels=5, role="color",
                   layout=("dim", "r", "g", "b", "w"), fields={}),
    "scanner": dict(label="Roboscan 518, Mode 3, 9 channels", channels=9, role="scanner",
                    fields=dict(control=0, dimmer_closed=0, dimmer_open=255,
                                pan_min=0.35, pan_max=0.65, tilt_min=0.35, tilt_max=0.65,
                                pan_invert=False, tilt_invert=False)),
    "laser": dict(label="KeoBin laser, 16 channels", channels=16, role="laser",
                  fields={"color_" + k: v for k, v in zip(
                      ("white", "red", "blue", "pink", "cyan", "yellow", "green"),
                      (5, 15, 25, 35, 45, 55, 65))}),
}

# The order profiles are offered in when adding or changing a fixture on the panel.
KINDS = tuple(PROFILES)


def channels(kind):
    return PROFILES[kind]["channels"]


def role(kind):
    return PROFILES[kind]["role"]


def label(kind):
    return PROFILES[kind]["label"]


def is_color(kind):
    return role(kind) == "color"

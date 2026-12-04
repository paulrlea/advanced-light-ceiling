"""Validated, versioned patch. Live verification is deliberately explicit."""
import copy
import json
import math
from pathlib import Path


def laser_fixture(address=201, name="Wall laser"):
    return dict(name=name, kind="laser", address=address, enabled=False,
                verified=False, trim=0.25,
                **{"color_"+k: v for k,v in zip(
                    ("white", "red", "blue", "pink", "cyan", "yellow", "green"),
                    (5,15,25,35,45,55,65))})


def default_config():
    fixtures = []
    for i, address in enumerate((1, 8, 15, 22)):
        fixtures.append(dict(name=f"PAR {i + 1}", kind="par", address=address,
                             enabled=True, trim=1.0,
                             sample_x=43.92 if i % 2 == 0 else 322.08,
                             sample_y=43.92 if i < 2 else 322.08,
                             strobe_off=0, manual=0, speed_off=0))
    for name, address in (("Scanner left", 101), ("Scanner right", 110)):
        fixtures.append(dict(name=name, kind="scanner", address=address,
                             enabled=False, verified=False, trim=0.5,
                             control=0, dimmer_closed=0, dimmer_open=255,
                             pan_min=0.35, pan_max=0.65, tilt_min=0.35, tilt_max=0.65,
                             pan_invert=False, tilt_invert=False))
    return dict(version=1, universe=1, hz=30, fixtures=fixtures, scenes={})


def number(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError(f"{label}: expected a finite number")
    if not low <= value <= high:
        raise ValueError(f"{label}: must be between {low} and {high}")
    return value


def integer(value, low, high, label):
    number(value, low, high, label)
    if int(value) != value:
        raise ValueError(f"{label}: expected an integer")
    return int(value)


def validate(config):
    config = copy.deepcopy(config)
    if config.get("version") != 1:
        raise ValueError("Unsupported DMX patch version")
    integer(config["universe"], 1, 63999, "Universe")
    integer(config["hz"], 10, 40, "Refresh rate")
    if not isinstance(config["fixtures"], list) or not config["fixtures"]:
        raise ValueError("A patch must contain fixtures")
    occupied, names = set(), set()
    par_index = 0
    for f in config["fixtures"]:
        if f.get("kind") not in ("par", "scanner", "laser"):
            raise ValueError("Unknown fixture profile")
        name = f.get("name", "")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("Fixture names must be nonempty and unique")
        names.add(name)
        count = {"par": 7, "scanner": 9, "laser": 16}[f["kind"]]
        address = integer(f["address"], 1, 513 - count, name + " address")
        slots = set(range(address, address + count))
        if occupied & slots:
            raise ValueError(f"{name}: overlapping DMX addresses")
        occupied |= slots
        if count == 7:
            f.pop("verified", None)  # Accept patches saved before PAR verification was removed.
        else:
            f.setdefault("verified", False)
        for key in ("enabled", "verified") if count != 7 else ("enabled",):
            if type(f[key]) is not bool:
                raise ValueError(f"{name}: {key} must be true or false")
        number(f["trim"], 0, 1, name + " trim")
        if count == 7:
            f.setdefault("sample_x", 43.92 if par_index % 2 == 0 else 322.08)
            f.setdefault("sample_y", 43.92 if par_index < 2 else 322.08)
            number(f["sample_x"], 0, 100000, "Ceiling sample X")
            number(f["sample_y"], 0, 100000, "Ceiling sample Y")
            par_index += 1
        if count == 16:
            for key in ("white", "red", "blue", "pink", "cyan", "yellow", "green"):
                integer(f["color_"+key], 0, 69, name + " color " + key)
            continue
        keys = ("strobe_off", "manual", "speed_off") if count == 7 else (
            "control", "dimmer_closed", "dimmer_open")
        for key in keys:
            integer(f[key], 0, 255, name + " " + key)
        if count == 9:
            # Only neutral fan/default values; never expose reset/lamp/stand-alone ranges.
            integer(f["control"], 0, 10, name + " neutral control")
            for axis in ("pan", "tilt"):
                lo = number(f[axis + "_min"], 0, 1, axis + " minimum")
                hi = number(f[axis + "_max"], 0, 1, axis + " maximum")
                if lo > hi:
                    raise ValueError(f"{name}: {axis} limits are reversed")
                if type(f[axis + "_invert"]) is not bool:
                    raise ValueError(f"{name}: invalid inversion")
    if not isinstance(config.get("scenes", {}), dict):
        raise ValueError("Scenes must be a mapping")
    return copy.deepcopy(config)


def load(path):
    path = Path(path)
    return validate(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else default_config()


def save(path, config):
    config = validate(config)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)

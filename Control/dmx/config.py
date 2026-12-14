"""The room patch: which fixtures exist, their type, start address and group.

Saved as JSON (default ~/.lightceiling/dmx.json):

    {"version": 3, "universe": 1, "hz": 30, "pin": "4821",
     "fixtures": [{"name": "PAR 1", "profile": "par7", "address": 1, "group": "wash"}, ...]}

`group` defaults to the profile's group. Older patches (versions 1 and 2) are migrated on load:
names and addresses carry over, room scenes and per-page settings are dropped.
"""
import copy
import json
import math
import os
import pathlib
import random
import tempfile

from . import profiles

VERSION = 3
# v1/v2 fixture kinds -> profile files
OLD_KINDS = {"par": "par7", "rgb3": "rgb3", "drgb4": "drgb4", "rgbw4": "rgbw4",
             "drgbw5": "drgbw5", "scanner": "roboscan518", "laser": "keobin16"}
FIXTURE_KEYS = {"name", "profile", "address", "group", "enabled",
                "pan_invert", "tilt_invert", "pan_range", "tilt_range"}


def new_pin():
    return f"{random.SystemRandom().randrange(10000):04d}"


def new_fixture(profile, name, address, **extra):
    f = dict(name=name, profile=profile, address=address, group=profiles.group(profile), enabled=True)
    f.update(extra)
    return f


# Room colour themes: "ceiling" follows the ceiling's palette; the others are fixed sets the
# PARs and scanners use instead (sRGB hex, as a colour picker shows them).
THEMES = {
    "ceiling": None,
    "christmas": ("C8102E", "0B6623", "FFC93C", "FFF1DC"),   # red, green, gold, warm white
}


# Themes the ceiling has as a palette of its own (lc::kPaletteCustom starts as Christmas). When the
# panel links the room to the ceiling, choosing one sets the ceiling's palette and the room follows.
CEILING_PALETTES = {"christmas": 25}


def theme_colors(name):
    """[(r, g, b) 0-1] for a fixed theme, or None for "ceiling"."""
    stops = THEMES.get(name)
    if not stops:
        return None
    return [tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) for h in stops]


def default_config():
    fixtures = [new_fixture("par7", f"PAR {i + 1}", address) for i, address in enumerate((1, 8, 15, 22))]
    fixtures += [new_fixture("roboscan518", name, address)
                 for name, address in (("Scanner left", 101), ("Scanner right", 110))]
    return dict(version=VERSION, universe=1, hz=30, pin=new_pin(), fixtures=fixtures)


def number(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError(f"{label}: expected a number")
    if not low <= value <= high:
        raise ValueError(f"{label}: must be between {low} and {high}")
    return value


def integer(value, low, high, label):
    number(value, low, high, label)
    if int(value) != value:
        raise ValueError(f"{label}: expected a whole number")
    return int(value)


def footprint(f):
    """(first, last) DMX channel a fixture uses."""
    return f["address"], f["address"] + profiles.channels(f["profile"]) - 1


def next_free_address(config, profile, start=1, skip=None):
    """The lowest start address >= start where a fixture of `profile` fits without overlap."""
    count = profiles.channels(profile)
    taken = set()
    for f in config["fixtures"]:
        if f is not skip:
            lo, hi = footprint(f)
            taken.update(range(lo, hi + 1))
    for address in range(max(1, start), 514 - count):
        if not taken & set(range(address, address + count)):
            return address
    raise ValueError("No room left in the universe for that fixture")


def migrate(config):
    """Bring a version 1 or 2 patch up to version 3."""
    config = copy.deepcopy(config)
    if config.get("version") == VERSION:
        return config
    if config.get("version") not in (1, 2, None):
        raise ValueError("Unsupported DMX patch version")
    fixtures = []
    for f in config.get("fixtures", []):
        kind = f.get("kind")
        if kind not in OLD_KINDS:
            raise ValueError(f"Unknown fixture kind {kind!r}")
        new = new_fixture(OLD_KINDS[kind], f.get("name", kind), f.get("address"),
                          enabled=f.get("enabled", True) if kind != "laser" else True)
        if kind == "scanner":
            for axis in ("pan", "tilt"):
                if f"{axis}_min" in f and f"{axis}_max" in f:
                    new[f"{axis}_range"] = [f[f"{axis}_min"], f[f"{axis}_max"]]
                if f.get(f"{axis}_invert"):
                    new[f"{axis}_invert"] = True
        fixtures.append(new)
    return dict(version=VERSION, universe=config.get("universe", 1), hz=config.get("hz", 30),
                pin=config.get("pin") or new_pin(), fixtures=fixtures)


def validate(config):
    """A checked copy of a patch. Raises ValueError naming the problem."""
    config = migrate(config)
    integer(config.get("universe"), 0, 32767, "Universe")
    integer(config.get("hz"), 10, 44, "Refresh rate")
    config.setdefault("theme", "ceiling")
    if config["theme"] not in THEMES:
        raise ValueError(f"Theme must be one of {', '.join(THEMES)}")
    pin = config.get("pin")
    if not (isinstance(pin, str) and len(pin) == 4 and pin.isdigit()):
        raise ValueError("Setup PIN must be 4 digits")
    if not isinstance(config.get("fixtures"), list):
        raise ValueError("Fixtures must be a list")
    names, occupied = set(), {}
    for i, f in enumerate(config["fixtures"]):
        if not isinstance(f, dict):
            raise ValueError(f"Fixture {i + 1} is not an object")
        unknown = set(f) - FIXTURE_KEYS
        if unknown:
            raise ValueError(f"Fixture {i + 1}: unknown setting {sorted(unknown)[0]!r}")
        name = f.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 40:
            raise ValueError(f"Fixture {i + 1}: name must be 1-40 characters")
        f["name"] = name = name.strip()
        if name in names:
            raise ValueError(f"Two fixtures are called {name!r}")
        names.add(name)
        profiles.get(f.get("profile"))
        f.setdefault("group", profiles.group(f["profile"]))
        if f["group"] not in profiles.GROUPS:
            raise ValueError(f"{name}: group must be one of {', '.join(profiles.GROUPS)}")
        f.setdefault("enabled", True)
        if type(f["enabled"]) is not bool:
            raise ValueError(f"{name}: enabled must be true or false")
        address = integer(f.get("address"), 1, 512, f"{name} address")
        f["address"] = address
        count = profiles.channels(f["profile"])
        if address + count - 1 > 512:
            raise ValueError(f"{name} (DMX {address}-{address + count - 1}) runs past channel 512")
        for slot in range(address, address + count):
            if slot in occupied:
                raise ValueError(f"{name} (DMX {address}-{address + count - 1}) overlaps "
                                 f"{occupied[slot]} at address {slot}")
            occupied[slot] = name
        for axis in ("pan", "tilt"):
            if f"{axis}_range" in f:
                low, high = f[f"{axis}_range"]
                number(low, 0, 1, f"{name} {axis} range")
                number(high, low, 1, f"{name} {axis} range")
            if type(f.get(f"{axis}_invert", False)) is not bool:
                raise ValueError(f"{name}: {axis}_invert must be true or false")
    return config


def load(path):
    path = pathlib.Path(path)
    if not path.exists():
        return validate(default_config())
    return validate(json.loads(path.read_text(encoding="utf-8")))


def save(path, config):
    """Atomic write: a power cut mid-save leaves the old patch, never half a file."""
    config = validate(config)
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".dmx-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(config, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
    return config

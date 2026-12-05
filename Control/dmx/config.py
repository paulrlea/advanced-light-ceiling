"""Validated, versioned patch: which fixtures exist and the DMX address each one starts at.

Every fixture is a profile (`kind`, see profiles.py) plus a user-set start address. Any fixture
may sit at any address in the universe as long as it doesn't overlap another. All enabled fixtures
get DMX output; there is no verification step.
"""
import copy
import json
import math
from pathlib import Path

from . import profiles

VERSION = 2
ROOM_CORNERS = ((43.92, 43.92), (322.08, 43.92), (43.92, 322.08), (322.08, 322.08))
# The installed ceiling (Visualizer.ino): 10 strips 30.5 cm apart, centred in a 366 cm room, running
# along y from 83 to 283 cm. A fixture with sample_row samples one point per strip at its sample_y.
STRIP_X = tuple(45.75 + 30.5 * i for i in range(10))
KICK_RUSH_END_Y = 85.0      # the row where Kick rush bars finish (lowest y, first cell is high y)
MAX_SAMPLES = 12            # points the Teensy samples per cue


def new_fixture(kind, name, address, **overrides):
    """A fixture of `kind` with that profile's defaults."""
    if kind not in profiles.PROFILES:
        raise ValueError(f"Unknown fixture profile {kind!r}")
    f = dict(name=name, kind=kind, address=address, enabled=True,
             trim=0.25 if profiles.role(kind) == "laser" else 0.5 if kind == "scanner" else 1.0)
    if profiles.is_color(kind):
        f.update(sample_x=183.0, sample_y=183.0, sample_row=False)
    f.update(copy.deepcopy(profiles.PROFILES[kind]["fields"]))
    f.update(overrides)
    return f


def sample_plan(config, position=None, limit=MAX_SAMPLES):
    """The ceiling points to sample and, for each colour fixture in patch order, the indices of
    the points it averages. A point fixture uses one point; a row fixture uses one point per strip
    across its row. Shared points are sampled once. Rows thin out (every 2nd, 5th strip, then the
    centre) until everything fits in `limit`. position(f) -> (x, y) overrides sample_x/sample_y."""
    position = position or (lambda f: (f["sample_x"], f["sample_y"]))
    colour = [f for f in config["fixtures"] if profiles.is_color(f["kind"])]
    for xs in (STRIP_X, STRIP_X[::2], STRIP_X[::5], (sum(STRIP_X) / len(STRIP_X),)):
        points, index, groups = [], {}, []
        for f in colour:
            x, y = position(f)
            wanted = [(sx, y) for sx in xs] if f.get("sample_row") else [(x, y)]
            group = []
            for point in wanted:
                key = (round(point[0], 1), round(point[1], 1))
                if key not in index:
                    index[key] = len(points)
                    points.append((float(point[0]), float(point[1])))
                group.append(index[key])
            groups.append(group)
        if len(points) <= limit:
            return points, groups
    # Still too many separate points: the first `limit` are sampled, the rest use the palette.
    return points[:limit], [[i for i in g if i < limit] for g in groups]


def laser_fixture(address=201, name="Wall laser"):
    return new_fixture("laser", name, address)


def default_config():
    fixtures = []
    for i, address in enumerate((1, 8, 15, 22)):
        x, y = ROOM_CORNERS[i]
        # All four PARs follow the row where Kick rush bars land (Paul, 2026-12-05).
        fixtures.append(new_fixture("par", f"PAR {i + 1}", address, sample_x=x,
                                    sample_y=KICK_RUSH_END_Y, sample_row=True))
    for name, address in (("Scanner left", 101), ("Scanner right", 110)):
        fixtures.append(new_fixture("scanner", name, address))
    return dict(version=VERSION, universe=1, hz=30, fixtures=fixtures, scenes={})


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


def footprint(f):
    """The DMX addresses a fixture occupies, first to last."""
    return f["address"], f["address"] + profiles.channels(f["kind"]) - 1


def next_free_address(config, kind, start=1, skip=None):
    """The lowest start address >= start where a `kind` fixture fits without overlapping."""
    count = profiles.channels(kind)
    taken = set()
    for f in config["fixtures"]:
        if f is skip or f.get("kind") not in profiles.PROFILES:
            continue
        lo, hi = footprint(f)
        taken.update(range(lo, hi + 1))
    for address in range(max(1, start), 514 - count):
        if not taken & set(range(address, address + count)):
            return address
    raise ValueError("No room left in the universe for that fixture")


def clashes(config):
    """Pairs of fixture names whose address ranges overlap (for the patch screen)."""
    out = []
    fx = [f for f in config["fixtures"] if f.get("kind") in profiles.PROFILES]
    for i, a in enumerate(fx):
        for b in fx[i + 1:]:
            (a0, a1), (b0, b1) = footprint(a), footprint(b)
            if a0 <= b1 and b0 <= a1:
                out.append((a["name"], b["name"]))
    return out


def migrate(config):
    """Bring an older saved patch up to the current version (in place)."""
    if config.get("version") == 1:
        for f in config.get("fixtures", []):
            f.pop("verified", None)  # verification no longer gates output
        config["version"] = VERSION
    return config


def validate(config):
    config = migrate(copy.deepcopy(config))
    if config.get("version") != VERSION:
        raise ValueError("Unsupported DMX patch version")
    integer(config["universe"], 1, 63999, "Universe")
    integer(config["hz"], 10, 44, "Refresh rate")
    if not isinstance(config["fixtures"], list) or not config["fixtures"]:
        raise ValueError("A patch must contain fixtures")
    occupied, names = {}, set()
    for f in config["fixtures"]:
        kind = f.get("kind")
        if kind not in profiles.PROFILES:
            raise ValueError(f"Unknown fixture profile {kind!r}")
        name = f.get("name", "")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("Fixture names must be nonempty and unique")
        names.add(name)
        # Fill in anything an older or hand-edited patch is missing.
        for key, value in profiles.PROFILES[kind]["fields"].items():
            f.setdefault(key, copy.deepcopy(value))
        f.pop("verified", None)
        count = profiles.channels(kind)
        address = integer(f["address"], 1, 513 - count, name + " address")
        for slot in range(address, address + count):
            if slot in occupied:
                raise ValueError(f"{name} (DMX {address}-{address + count - 1}) overlaps "
                                 f"{occupied[slot]} at address {slot}")
            occupied[slot] = name
        if type(f.get("enabled")) is not bool:
            raise ValueError(f"{name}: enabled must be true or false")
        number(f["trim"], 0, 1, name + " trim")
        role = profiles.role(kind)
        if role == "color":
            f.setdefault("sample_x", 183.0)
            f.setdefault("sample_y", 183.0)
            number(f["sample_x"], 0, 100000, "Ceiling sample X")
            number(f["sample_y"], 0, 100000, "Ceiling sample Y")
            f.setdefault("sample_row", False)
            if type(f["sample_row"]) is not bool:
                raise ValueError(f"{name}: sample_row must be true or false")
            for key in profiles.PROFILES[kind]["fields"]:
                integer(f[key], 0, 255, f"{name} {key}")
        elif role == "laser":
            for key in ("white", "red", "blue", "pink", "cyan", "yellow", "green"):
                integer(f["color_" + key], 0, 69, name + " color " + key)
        else:
            for key in ("control", "dimmer_closed", "dimmer_open"):
                integer(f[key], 0, 255, name + " " + key)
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
    config.setdefault("scenes", {})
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

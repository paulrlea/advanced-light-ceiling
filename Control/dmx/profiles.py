"""Fixture profiles: one JSON file per fixture type in Control/dmx/fixtures/.

A profile lists what each DMX channel does ("channel jobs"), in order. The looks drive jobs, not
fixture models, so a new fixture type is a new JSON file and works with every look:

    {"name": "Generic RGBW PAR", "group": "wash",
     "channels": ["dimmer", "red", "green", "blue", "white", "strobe"]}

Jobs:
  dimmer                 master level (optional "dimmer_range": [low, high], 0 when off)
  red green blue white   colour; white takes the common part of red, green and blue
  amber uv               held at 0 for now
  strobe speed gobo      held at 0 (open, no hardware strobe; the strobe pad flashes the dimmer)
  color_wheel            nearest slot from "color_wheel": [[value, [r, g, b]], ...]
  pan tilt               coarse position; pan_fine / tilt_fine add the low byte
                         ("pan_range" / "tilt_range" limit travel, as fractions 0-1)
  fixed:N                always N
Groups: wash (colour lights), beam (movers and scanners), fx (lasers and effects).
"""
import json
import pathlib

FOLDER = pathlib.Path(__file__).resolve().parent / "fixtures"
GROUPS = ("wash", "beam", "fx")
JOBS = {"dimmer", "red", "green", "blue", "white", "amber", "uv", "strobe", "speed", "gobo",
        "color_wheel", "pan", "pan_fine", "tilt", "tilt_fine"}
COLOR_JOBS = {"red", "green", "blue", "white"}

_cache = None


def check(profile, name="profile"):
    """Raise ValueError if a profile is malformed. Returns it."""
    if not isinstance(profile, dict) or not isinstance(profile.get("name"), str):
        raise ValueError(f"{name}: needs a name")
    if profile.get("group") not in GROUPS:
        raise ValueError(f"{name}: group must be one of {', '.join(GROUPS)}")
    channels = profile.get("channels")
    if not isinstance(channels, list) or not 1 <= len(channels) <= 64:
        raise ValueError(f"{name}: needs 1-64 channels")
    for job in channels:
        if isinstance(job, str) and job.startswith("fixed:"):
            value = job[6:]
            if not value.isdigit() or int(value) > 255:
                raise ValueError(f"{name}: {job} must be fixed:0 to fixed:255")
        elif job not in JOBS:
            raise ValueError(f"{name}: unknown channel job {job!r}")
    for key in ("pan_range", "tilt_range", "dimmer_range"):
        if key in profile:
            low, high = profile[key]
            top = 255 if key == "dimmer_range" else 1
            if not 0 <= low <= high <= top:
                raise ValueError(f"{name}: bad {key}")
    for value, rgb in profile.get("color_wheel", []):
        if not 0 <= value <= 255 or len(rgb) != 3:
            raise ValueError(f"{name}: bad color_wheel slot")
    if "color_wheel" in channels and not profile.get("color_wheel"):
        raise ValueError(f"{name}: a color_wheel channel needs a color_wheel table")
    return profile


def load_all(folder=FOLDER):
    """{profile id: profile}, the id being the file name without .json. Bad files are skipped
    with their error kept in `errors()` so one typo can't stop the lights."""
    global _cache, _errors
    result, _errors = {}, {}
    for path in sorted(pathlib.Path(folder).glob("*.json")):
        try:
            result[path.stem] = check(json.loads(path.read_text(encoding="utf-8")), path.name)
        except (ValueError, TypeError, OSError, json.JSONDecodeError) as exc:
            _errors[path.stem] = str(exc)
    _cache = result
    return result


_errors = {}


def errors():
    return dict(_errors)


def all_profiles():
    return _cache if _cache is not None else load_all()


def get(profile_id):
    profiles = all_profiles()
    if profile_id not in profiles:
        raise ValueError(f"Unknown fixture type {profile_id!r}")
    return profiles[profile_id]


def channels(profile_id):
    return len(get(profile_id)["channels"])


def label(profile_id):
    return get(profile_id)["name"]


def group(profile_id):
    return get(profile_id)["group"]

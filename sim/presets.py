"""Effect presets: named parameter sets stored as sim/presets/<effect>__<name>.json.

Values are keyed by parameter name, so presets survive parameters being added or
reordered; unknown names are ignored when loading.
"""

import json
import pathlib
import re

PRESET_DIR = pathlib.Path(__file__).resolve().parent / "presets"


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "preset"


def list_for(effect_name):
    found = []
    for path in sorted(PRESET_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("effect") == effect_name and isinstance(data.get("params"), dict):
            found.append(dict(name=data.get("name", path.stem), params=data["params"], path=path))
    return found


def save(effect_name, preset_name, values):
    PRESET_DIR.mkdir(exist_ok=True)
    path = PRESET_DIR / f"{_slug(effect_name)}__{_slug(preset_name)}.json"
    data = {"effect": effect_name, "name": preset_name, "params": {k: round(v, 4) for k, v in values.items()}}
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path

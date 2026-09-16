"""Effect presets: named parameter sets stored as sim/presets/<effect>__<name>.json.

Values are keyed by parameter name, so presets survive parameters being added or
reordered; unknown names are ignored when loading.
"""

import json
import pathlib
import re

PRESET_DIR = pathlib.Path(__file__).resolve().parent / "presets"

# The control panel recalls presets from pads (PANEL_PLAN -> Pads): three fixed slots per effect,
# in its own folder. Same file shape as above, so the simulator can write straight into a slot and
# the panel picks it up with no export step.
PANEL_PRESET_DIR = pathlib.Path(__file__).resolve().parents[1] / "Control" / "presets"
PANEL_SLOTS = 3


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


def panel_slot_path(effect_name, slot):
    """Control/presets/<effect>__slot<N>.json, matching Model._preset_path (slot is 1-based)."""
    return PANEL_PRESET_DIR / f"{_slug(effect_name)}__slot{slot}.json"


def panel_slots(effect_name):
    """[(slot, name or None)] for this effect's three control-panel pad slots."""
    found = []
    for slot in range(1, PANEL_SLOTS + 1):
        path = panel_slot_path(effect_name, slot)
        name = None
        if path.exists():
            try:
                name = json.loads(path.read_text(encoding="utf-8")).get("name")
            except (OSError, json.JSONDecodeError):
                name = "unreadable"
        found.append((slot, name))
    return found


def save_to_panel(effect_name, slot, values, name=None):
    """Write a preset the control panel can recall from a pad. Returns the path."""
    PANEL_PRESET_DIR.mkdir(parents=True, exist_ok=True)
    path = panel_slot_path(effect_name, slot)
    data = {"effect": effect_name, "name": name or f"{effect_name} {slot}",
            "params": {k: round(v, 4) for k, v in values.items()}}
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def load_panel_slot(effect_name, slot):
    """The values in a panel slot, or None if it is empty or unreadable."""
    path = panel_slot_path(effect_name, slot)
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("params")
    except (OSError, json.JSONDecodeError):
        return None


def save(effect_name, preset_name, values):
    PRESET_DIR.mkdir(exist_ok=True)
    path = PRESET_DIR / f"{_slug(effect_name)}__{_slug(preset_name)}.json"
    data = {"effect": effect_name, "name": preset_name, "params": {k: round(v, 4) for k, v in values.items()}}
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path

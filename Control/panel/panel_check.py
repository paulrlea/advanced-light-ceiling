"""Headless check of the panel's input decoding and state, with no controller or Teensy.

    python Control/panel/panel_check.py

Replays a recorded MPK capture through the decoder, then drives the model with synthetic
messages and checks what reaches the link.
"""

import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import mido  # noqa: E402

from link import NullLink  # noqa: E402
from midi_in import Decoder, Joy, Key, Knob, Pad  # noqa: E402
from model import Model  # noqa: E402

FIXTURE = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "mpk_relative_knobs.log"

failures = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{'  ' + detail if detail else ''}")
    if not ok:
        failures.append(label)


def replay(path):
    """Yields mido messages from a midi_listen.py log."""
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 1)
        if len(parts) != 2 or not parts[0].replace(".", "").isdigit():
            continue
        try:
            yield mido.parse_string(parts[1])
        except ValueError:
            continue


def test_capture():
    print("recorded capture (relative knobs, joystick up/down, one pad):")
    events = []
    decoder = Decoder()
    for msg in replay(FIXTURE):
        events.extend(decoder.decode(msg))

    knobs = [e for e in events if isinstance(e, Knob)]
    pads = [e for e in events if isinstance(e, Pad)]
    joys = [e for e in events if isinstance(e, Joy)]

    check("every knob seen", len({k.index for k in knobs}) == 8, f"{len({k.index for k in knobs})}/8")
    check("knob deltas are +-1 or +-2", all(abs(k.delta) in (1, 2) for k in knobs),
          f"{sorted({k.delta for k in knobs})}")
    both_ways = all(any(k.index == i and k.delta > 0 for k in knobs)
                    and any(k.index == i and k.delta < 0 for k in knobs) for i in range(8))
    check("each knob turned both ways", both_ways)
    check("pad 1 of bank A decoded", any(p.bank == "A" and p.index == 0 for p in pads))
    check("joystick up and down seen", {j.direction for j in joys} == {"up", "down"},
          f"{sorted({j.direction for j in joys})}")
    check("joystick amounts within 0-1", all(0 <= j.amount <= 1 for j in joys))
    releases = [j for j in joys if j.amount == 0]
    check("both joystick pushes released", len(releases) == 2, f"{len(releases)} releases")
    check("no spring-back blip leaked through",
          all(not (j.amount and j.amount < 0.02) for j in joys))


def messages_for(kind, **kwargs):
    return mido.Message(kind, **kwargs)


def test_model():
    print("model behaviour:")
    with tempfile.TemporaryDirectory() as tmp:
        link = NullLink()
        model = Model(link=link, preset_dir=tmp)
        decoder = Decoder()
        start = model.effect.name

        def feed(msg):
            for event in decoder.decode(msg):
                model.apply(event)

        # A knob click changes the first parameter of the current effect and sends it.
        first = model.page_settings()[0]
        before = first.value
        feed(messages_for("control_change", channel=0, control=16, value=1))
        check("knob raises a value", first.value > before, f"{before} -> {first.value}")
        check("one command sent", link.log and link.log[-1][1].startswith(f"set fx.{first.name}"),
              link.log[-1][1] if link.log else "nothing")
        feed(messages_for("control_change", channel=0, control=16, value=127))
        check("counter-clockwise returns it", first.value == before, f"{first.value}")

        # Bank A pad selects an effect.
        feed(messages_for("note_on", channel=9, note=18, velocity=100))
        feed(messages_for("note_off", channel=9, note=18, velocity=0))
        check("pad A3 selects the third effect", model.effect.index == 2, model.effect.name)
        check("effect change was sent", any("effect 2" == t for _, t in link.log))
        check("knob page follows the effect", model.page_settings()[0].name ==
              model.effects[2].settings[0].name)

        # Bank B pads: page switching.
        for note in (37, 38):                       # pad B6 = sound page, pad B7 = global page
            feed(messages_for("note_on", channel=9, note=note, velocity=100))
            feed(messages_for("note_off", channel=9, note=note, velocity=0))
        check("page pads switch pages", model.page == "global", model.page)
        model.set_page("effect")

        # Joystick right steps to the next effect, and only once per push.
        index = model.effect_index
        for value in (90, 127, 120):
            feed(messages_for("control_change", channel=0, control=81, value=value))
        check("joystick right advances once", model.effect_index == index + 1, model.effect.name)
        feed(messages_for("control_change", channel=0, control=81, value=0))
        feed(messages_for("control_change", channel=0, control=81, value=127))
        check("re-arms after release", model.effect_index == index + 2, model.effect.name)

        # Joystick up boosts brightness and restores it on release.
        brightness = model.setting("brightness", "global")
        brightness.value = 0.5
        feed(messages_for("control_change", channel=0, control=82, value=127))
        boosted = brightness.value
        feed(messages_for("control_change", channel=0, control=82, value=0))
        check("up boosts brightness", boosted > 0.5, f"{boosted}")
        check("release restores it", brightness.value == 0.5, f"{brightness.value}")

        # Presets: hold to save, tap to recall.
        model.select_effect(0)
        tuned = next(s for s in model.page_settings() if not s.step)   # a continuous one
        tuned.value = tuned.clamped(tuned.value + 5 * tuned.nudge)
        feed(messages_for("note_on", channel=9, note=32, velocity=100))     # pad B1 down
        model._pad_down_at[("B", 0)] -= 1.5                                 # pretend it was held
        feed(messages_for("note_off", channel=9, note=32, velocity=0))
        saved = tuned.value
        check("hold saves a preset", model.preset_names[0] is not None, str(model.preset_names[0]))
        tuned.value = tuned.default
        feed(messages_for("note_on", channel=9, note=32, velocity=100))     # tap to recall
        feed(messages_for("note_off", channel=9, note=32, velocity=0))
        check("tap recalls it", tuned.value == saved, f"{tuned.value} vs {saved}")

        # Keys are parked but still visible.
        feed(messages_for("note_on", channel=0, note=60, velocity=80))
        check("keys reach the model", model.last_key is not None and model.last_key[0] == 60)

        # Pads in CC and program-change mode act the same as note mode.
        model.select_effect(0)
        feed(messages_for("control_change", channel=9, control=17, value=127))
        feed(messages_for("control_change", channel=9, control=17, value=0))
        check("CC-mode pad selects an effect", model.effect_index == 1, model.effect.name)
        feed(messages_for("program_change", channel=9, program=18))
        check("PROG-mode pad selects an effect", model.effect_index == 2, model.effect.name)


def main():
    test_capture()
    test_model()
    print(f"\n{'all checks passed' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

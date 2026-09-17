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
import model as model_mod  # noqa: E402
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

        def feed(msg):
            for event in decoder.decode(msg):
                model.apply(event)

        def tap(note, channel=9, hold=0.0):
            feed(messages_for("note_on", channel=channel, note=note, velocity=100))
            if hold:
                key = ("A" if note < 24 else "B", (note - 16) % 16 % 8)
                model._pad_down_at[key] -= hold
            feed(messages_for("note_off", channel=channel, note=note, velocity=0))

        # K1 is the reserved strobe rate, on every page.
        for page in ("effect", "sound", "global"):
            model.set_page(page)
            check(f"K1 is the strobe rate on the {page} page",
                  model.page_settings()[0].name == "strobe_bpm",
                  model.page_settings()[0].name)
        def by_name(name):
            return next(e.index for e in model.effects if e.name == name)

        model.set_page("effect")

        # K2 is the effect's first continuous parameter and a click sends it.
        first = model.page_settings()[1]
        before = first.value
        feed(messages_for("control_change", channel=0, control=17, value=1))
        check("K2 raises the first effect parameter", first.value > before,
              f"{first.name} {before} -> {first.value}")
        check("the change was sent", link.log[-1][1].startswith(f"set fx.{first.name}"),
              link.log[-1][1])
        feed(messages_for("control_change", channel=0, control=17, value=127))
        check("counter-clockwise returns it", abs(first.value - before) < 1e-6, f"{first.value}")

        # Two taps to change effect: the first only arms a preview.
        first_effect, second_effect = model.effects[0].name, model.effects[1].name
        tap(17)                                     # bank A pad 2 = the second effect
        check("one tap does not change the effect", model.effect.name == first_effect,
              model.effect.name)
        check("one tap arms it", model.armed_effect is not None
              and model.preview_effect().name == second_effect, model.preview_effect().name)
        check("nothing was sent yet", not any(t.startswith("effect") for _, t in link.log))
        tap(17)
        check("the second tap switches", model.effect.name == second_effect, model.effect.name)
        check("the switch was sent", any(t.startswith("effect") for _, t in link.log))
        check("the preview follows the live effect", model.armed_effect is None
              and model.preview_effect().name == second_effect)

        # An expired window re-arms instead of switching.
        tap(18)                                     # pad 3 = the third effect
        model.armed_effect = (model.armed_effect[0], model.armed_effect[1] - model_mod.ARM_S - 0.1)
        tap(18)
        check("a lapsed window re-arms, never switches", model.effect.name == second_effect
              and model.armed_effect is not None, model.effect.name)
        model.armed_effect = None

        # Pad A5 is a hold-to-strobe and never an effect.
        was = model.effect.name
        feed(messages_for("note_on", channel=9, note=20, velocity=120))
        check("holding pad A5 starts the strobe", model.strobing)
        check("strobe rate and state were sent",
              any(t.startswith("set strobe_bpm") for _, t in link.log)
              and link.log[-1][1] == "set strobe 1", link.log[-1][1])
        feed(messages_for("note_off", channel=9, note=20, velocity=0))
        check("releasing stops it", not model.strobing and link.log[-1][1] == "set strobe 0",
              link.log[-1][1])
        check("it never changed the effect", model.effect.name == was)

        # Bank B: toggles, presets, page cycling (on an effect with toggles and no trigger).
        model.select_effect(by_name("Spectrum bars"))
        toggle = model.toggle_pads()[0]
        check("a toggle sits on pad B1", toggle is not None and toggle.is_toggle,
              toggle.name if toggle else "none")
        flipped = toggle.value
        tap(32)
        check("pad B1 flips it", toggle.value != flipped, f"{flipped} -> {toggle.value}")
        check("toggles stay off the knobs",
              all(not s.is_toggle for s in model.page_settings()))
        tap(38)
        check("pad B7 cycles the knob page", model.page == "sound", model.page)
        model.set_page("effect")
        check("pad B8 is a third preset slot while nothing needs paging",
              model.b8_role() == "preset" and model.preset_pads() == (4, 5, 7),
              f"{model.b8_role()} {model.preset_pads()}")

        # Presets: hold to save, tap to recall.
        tuned = next(s for s in model.page_settings()[1:] if not s.step)
        tuned.value = tuned.clamped(tuned.value + 5 * tuned.nudge)
        saved = tuned.value
        tap(36, hold=1.5)                           # pad B5
        check("hold saves a preset", model.preset_names[0] is not None, str(model.preset_names[0]))
        tuned.value = tuned.default
        tap(36)
        check("tap recalls it", abs(tuned.value - saved) < 1e-6, f"{tuned.value} vs {saved}")

        # Pad B8 is the effect's trigger when it has one: press fires, release lets go.
        model.select_effect(by_name("Build & drop"))
        check("pad B8 is the trigger on an effect that has one",
              model.b8_role() == "trigger" and model.preset_pads() == (4, 5), model.b8_role())
        feed(messages_for("note_on", channel=9, note=39, velocity=127))
        check("pressing B8 fires it at full velocity", link.log[-1][1] == "trigger 1 1.00", link.log[-1][1])
        check("it shows as held", model.triggering)
        feed(messages_for("note_off", channel=9, note=39, velocity=0))
        check("releasing B8 lets go", link.log[-1][1] == "trigger 0" and not model.triggering,
              link.log[-1][1])

        # Keys choose palettes: black keys multi-colour, white keys colour families.
        feed(messages_for("note_on", channel=0, note=60, velocity=80))
        check("keys reach the model", model.last_key is not None and model.last_key[0] == 60)
        palette = model.setting("palette", "global")
        check("middle C (a white key) picks a colour family",
              palette is not None and model.palettes[int(palette.value)]["family"], palette.text())
        feed(messages_for("note_on", channel=0, note=49, velocity=80))   # the first black key
        check("the first black key picks the first multi-colour palette",
              int(palette.value) == 0 and link.log[-1][1] == "set palette 0",
              f"{palette.text()} / {link.log[-1][1]}")
        check("every palette has exactly one key",
              sorted(model_mod.palette_for_note(model_mod.KEYS_BASE_NOTE + n) for n in range(25))
              == list(range(25)))
        model.apply_report("palette", 3)
        check("a palette the ceiling picked by itself is mirrored", int(palette.value) == 3, palette.text())
        mode = model.setting("color_mode", "global")
        check("colour modes show by name", mode is not None and mode.text() == "defaults",
              mode.text() if mode else "no color_mode")

        # Resending the state puts the colour before the effect, so the mode applies the same way.
        link.log.clear()
        model.resync()
        sent = [t for _, t in link.log]
        effect_at = next(i for i, t in enumerate(sent) if t.startswith("effect"))
        check("resync sends the colour before the effect",
              all(any(t.startswith(f"set {name}") for t in sent[:effect_at]) for name in model_mod.COLOR_SETTINGS),
              " | ".join(sent[:effect_at + 1]))

        # Pads in CC and program-change mode behave the same (two taps, same pad).
        model.select_effect(0)
        feed(messages_for("control_change", channel=9, control=17, value=127))
        feed(messages_for("control_change", channel=9, control=17, value=0))
        feed(messages_for("program_change", channel=9, program=17))
        check("CC and PROG pads arm then commit", model.effect.name == model.effects[1].name,
              model.effect.name)

        # Every parameter the panel can show has a hand-written label (labels.py), not a fallback.
        import labels
        names = [st.name for e in model.effects for st in e.settings] + \
                [st.name for st in model.sound + model.globals]
        unlabelled = labels.missing(names)
        check("every parameter has a label in labels.py", not unlabelled,
              "add: " + ", ".join(unlabelled) if unlabelled else f"{len(set(names))} parameters")
        check("units come from the name", labels.unit_for("speed_cm_s") == "cm/s"
              and labels.label_for("speed_cm_s") == "Speed"
              and model.setting("strobe_bpm", "global").display_unit == "BPM")

        # Exit chord: hold pads B5 + B6 together. The chord must never recall or save a preset.
        sent_before = len(link.log)
        feed(messages_for("note_on", channel=9, note=36, velocity=100))     # B5
        feed(messages_for("note_on", channel=9, note=37, velocity=100))     # B6
        check("B5+B6 together starts the exit hold", model.exit_progress() is not None)
        model.exit_since -= model_mod.EXIT_HOLD_S                            # pretend it was held
        check("held long enough, exit is due", model.exit_due())
        feed(messages_for("note_off", channel=9, note=36, velocity=0))
        feed(messages_for("note_off", channel=9, note=37, velocity=0))
        check("the chord recalled and saved nothing",
              len(link.log) == sent_before and "preset" not in model.message, model.message)
        check("letting go cancels a pending exit", model.exit_progress() is None)
        tap(36)
        check("a lone B5 tap is still a preset recall", "preset" in model.message, model.message)


def main():
    test_capture()
    test_model()
    print(f"\n{'all checks passed' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

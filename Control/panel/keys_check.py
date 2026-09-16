"""Check the keyboard fallback: the panel must be fully usable with no controller attached.

    python Control/panel/keys_check.py

Runs offscreen, so no window appears.
"""

import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import model as model_mod  # noqa: E402
from link import NullLink  # noqa: E402
from model import Model  # noqa: E402
from ui import PanelWindow  # noqa: E402

failures = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{'  ' + detail if detail else ''}")
    if not ok:
        failures.append(label)


def press(window, key, text="", release=True, shift=False):
    mods = (QtCore.Qt.KeyboardModifier.ShiftModifier if shift
            else QtCore.Qt.KeyboardModifier.NoModifier)
    window.keyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, mods, text))
    if release:
        window.keyReleaseEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyRelease, key, mods, text))


def main():
    app = QtWidgets.QApplication([])
    link = NullLink()
    model = Model(link=link)
    window = PanelWindow(model, link, lambda: (False, "no controller (disabled)"))
    window.resize(1280, 720)

    print("knob selection and nudging:")
    press(window, QtCore.Qt.Key.Key_Right)
    check("right arrow picks a knob", model.selected_knob == 0, str(model.selected_knob))
    press(window, QtCore.Qt.Key.Key_Right)
    check("right again moves on", model.selected_knob == 1, str(model.selected_knob))
    press(window, QtCore.Qt.Key.Key_Left)
    press(window, QtCore.Qt.Key.Key_Left)
    check("left wraps to the last knob", model.selected_knob == len(model.page_settings()) - 1,
          str(model.selected_knob))

    press(window, QtCore.Qt.Key.Key_Right)          # back to K1: the reserved strobe rate
    setting = model.page_settings()[model.selected_knob]
    before = setting.value
    press(window, QtCore.Qt.Key.Key_Up)
    check("up raises the selected knob", setting.value > before, f"{before} -> {setting.value}")
    press(window, QtCore.Qt.Key.Key_Down)
    check("down lowers it again", abs(setting.value - before) < 1e-6, str(setting.value))
    press(window, QtCore.Qt.Key.Key_Up, shift=True)
    check("shift makes it a bigger step", abs(setting.value - before - 10 * setting.nudge) < 1e-6,
          str(setting.value))
    check("the change was sent", link.log[-1][1].startswith("set strobe_bpm"), link.log[-1][1])

    print("pads:")
    second = model.effects[1].name
    press(window, QtCore.Qt.Key.Key_2, "2")
    check("'2' arms the second effect", model.armed_effect is not None
          and model.preview_effect().name == second, model.preview_effect().name)
    press(window, QtCore.Qt.Key.Key_2, "2")
    check("a second press commits it", model.effect.name == second, model.effect.name)

    window.keyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_5,
                                         QtCore.Qt.KeyboardModifier.NoModifier, "5"))
    check("holding '5' strobes", model.strobing)
    window.keyReleaseEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyRelease, QtCore.Qt.Key.Key_5,
                                           QtCore.Qt.KeyboardModifier.NoModifier, "5"))
    check("releasing stops it", not model.strobing)

    model.select_effect(next(e.index for e in model.effects if e.name == "Spectrum bars"))  # has toggles
    toggle = model.toggle_pads()[0]
    was = toggle.value
    press(window, QtCore.Qt.Key.Key_Q, "q")
    check("'q' flips the first toggle", toggle.value != was, f"{was} -> {toggle.value}")
    page_was = model.page
    press(window, QtCore.Qt.Key.Key_U, "u")         # bank B pad 7
    check("'u' cycles the knob page", model.page != page_was, f"{page_was} -> {model.page}")

    print("joystick:")
    model.set_page("effect")
    index = model.effect_index
    press(window, QtCore.Qt.Key.Key_X)              # next effect
    check("'x' steps to the next effect", model.effect_index == index + 1, model.effect.name)
    press(window, QtCore.Qt.Key.Key_Z)              # previous
    check("'z' steps back", model.effect_index == index, model.effect.name)
    brightness = model.setting("brightness", "global")
    brightness.value = 0.5
    window.keyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_C,
                                         QtCore.Qt.KeyboardModifier.NoModifier, "c"))
    boosted = brightness.value
    window.keyReleaseEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyRelease, QtCore.Qt.Key.Key_C,
                                           QtCore.Qt.KeyboardModifier.NoModifier, "c"))
    check("'c' boosts brightness while held", boosted > 0.5, str(boosted))
    check("releasing restores it", abs(brightness.value - 0.5) < 1e-6, str(brightness.value))

    print("every control has a key:")
    keyed = set(window.BANK_A_KEYS) | set(window.BANK_B_KEYS)
    check("16 pads have 16 keys", len(keyed) == 16, str(len(keyed)))
    check("all four joystick directions", len(window.JOY_KEYS) == 4)
    check("the knobs are reachable", model_mod.KNOBS_PER_PAGE + 1 == len(model.page_settings()))

    print(f"\n{'all checks passed' if not failures else str(len(failures)) + ' FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

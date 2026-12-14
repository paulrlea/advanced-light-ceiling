"""LED ceiling simulator: strip layouts, diffusers and the shared C++ effects.

  python sim/simulator.py                                     # synthetic music, default layout
  python sim/simulator.py --source teensy                     # live bands from the Visualizer sketch
  python sim/simulator.py --source pc                         # this PC's audio output, processed like the Teensy
  python sim/simulator.py --source silence --effect Pulse --set base=0.8   # nothing playing; override a parameter
  python sim/simulator.py --source recordings/rec_x.npz       # replay a recording
  python sim/simulator.py --layout sim/layouts/x.json --effect "Bass ripple"
  python sim/simulator.py --duration 12 --screenshot shot.png # automated check: run, save window, exit
                                                              # (the first build takes ~5-8 s of that)
  python sim/simulator.py --teensy                            # drive the Teensy LED firmware (in place of
                                                              # the Potato) and render from its audio

Saving any file under effects/src/ (or sim/native/) rebuilds the effect DLL and
hot-reloads it without restarting; compile errors show in the panel and the
previous build keeps running.
"""

import argparse
import collections
import datetime
import pathlib
import random
import threading
import time

import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

import ceiling_link
import control_server
import dsp
import layout as layouts
import native
import presets
import sources
from render import SurfaceRenderer
from fixtures import FixtureMap
from strip_test import StripTester

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORDINGS = ROOT / "recordings"
SOUND_UNITS = {"range": "dB", "attack": "ms", "release": "ms", "normtime": "s"}
SOURCE_KEYS = ("synthetic", "silence", "teensy", "pc")
SOURCE_CHOICES = ("Synthetic demo", "Silence", "Teensy (live)", "PC audio (loopback)", "Open recording...")

ANALYZER_FPS = 86.2
# LED frames run on their own clock, as on the ceiling: by default as fast as the layout's slowest
# data output can send them (layout.data_timing), capped here. The screen shows the average of the
# LED frames since its last update, which is what an eye integrates.
LED_FPS_CAP = 400.0
LED_CATCHUP_S = 0.25  # after a stall, skip ahead rather than rendering a burst of old frames
CONTROL_PROTOCOL = 2  # bumped when the control commands change shape (see control_server)
COLOR_MODES = ("Defaults", "Hold", "Random", "Cycle")  # lc::Show::ColorMode order
# How long a just-booted ceiling stays dark waiting to hear from a panel. Long enough for a
# panel that is already running to notice and answer (its link retries every RETRY_S = 0.5 s,
# plus a hello/state round trip), and no longer: with nobody there, the show should start.
def _hex_srgb(linear):
    """A linear-light 0-1 RGB colour as #rrggbb for a screen."""
    r, g, b = (int(round(255 * max(0.0, min(1.0, float(c))) ** (1 / 2.2))) for c in linear)
    return f"#{r:02x}{g:02x}{b:02x}"


def _palette_icon(colors, width=64, height=12):
    """A small gradient swatch of a palette's 16 colours."""
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_RGB32)
    for x in range(width):
        image.setPixelColor(x, 0, QtGui.QColor(_hex_srgb(colors[x * len(colors) // width])))
    painter = QtGui.QPainter(image)
    painter.drawImage(QtCore.QRect(0, 1, width, height - 1), image.copy(0, 0, width, 1))
    painter.end()
    return QtGui.QIcon(QtGui.QPixmap.fromImage(image))


BOOT_WAIT_S = 1.5
BOOT_WAIT_GRACE_S = 1.0  # a panel is connected but hasn't spoken yet: give it a moment
RESTART_MARGIN_S = 2.0   # uptime difference that counts as "one of us just restarted" (as the panel's)
HISTORY_S = 10.0


class ParamControl(QtWidgets.QWidget):
    """Slider + spin box (or a checkbox for on/off params) bound to one effect parameter."""

    changed = QtCore.Signal(int, float)

    def __init__(self, index, info):
        super().__init__()
        self.index = index
        self.info = info
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.setToolTip(info["description"])
        if info["step"] == 1 and info["min"] == 0 and info["max"] == 1:
            self.check = QtWidgets.QCheckBox()
            self.check.setChecked(info["value"] >= 0.5)
            self.check.toggled.connect(lambda on: self.changed.emit(self.index, 1.0 if on else 0.0))
            row.addWidget(self.check)
            row.addStretch()
            return
        self.check = None
        self.slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.spin = QtWidgets.QDoubleSpinBox()
        self.spin.setRange(info["min"], info["max"])
        self.spin.setDecimals(0 if info["step"] >= 1 else 3)
        self.spin.setSingleStep(info["step"] or (info["max"] - info["min"]) / 100)
        self.spin.setFixedWidth(80)
        self.set_value(info["value"])
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        row.addWidget(self.slider)
        row.addWidget(self.spin)

    def set_value(self, value):
        if self.check:
            self.check.setChecked(value >= 0.5)
            return
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.spin.setValue(value)
        span = self.info["max"] - self.info["min"]
        self.slider.setValue(int(round((value - self.info["min"]) / span * 1000)) if span else 0)
        for w in (self.slider, self.spin):
            w.blockSignals(False)

    def _from_slider(self, pos):
        value = self.info["min"] + pos / 1000 * (self.info["max"] - self.info["min"])
        self.spin.blockSignals(True)
        self.spin.setValue(value)
        self.spin.blockSignals(False)
        self.changed.emit(self.index, value)

    def _from_spin(self, value):
        self.set_value(value)
        self.changed.emit(self.index, value)


class Simulator(QtWidgets.QMainWindow):
    def __init__(self, args):
        super().__init__()
        self.setWindowTitle("LightCeiling simulator")
        self.resize(1500, 900)
        self.layout_path = pathlib.Path(args.layout).resolve()
        self.layout = layouts.load(self.layout_path)
        self.engine = None
        self.effect_name = args.effect
        self.param_memory = collections.defaultdict(dict)  # effect name -> {param: value}, survives reloads
        self.renderer = SurfaceRenderer()
        self.source = sources.SyntheticSource()
        self.history = collections.deque()
        self.t0 = self.last_tick = time.perf_counter()
        self.frames = 0          # screen updates
        self.fps = 0.0
        self.led_frames = self.audio_frames = 0
        self.led_rate = self.audio_rate = 0.0
        self.fps_mark = (self.t0, 0, 0, 0)
        self.led_fps_arg = getattr(args, "led_fps", 0.0)
        self.led_fps = self.led_fps_arg or ANALYZER_FPS  # auto: set from the layout in apply_layout
        self.led_t = None
        self.last_features = None
        self.build_result = None
        self.building = False
        self.onset_flash = self.bass_flash = 0.0
        self.dsp_overrides = {}  # sound settings sent by the panel while no PC audio source ran
        self.control = None
        self.session = random.getrandbits(32)  # changes every restart; the panel watches it
        # A ceiling that has just booted shows nothing until a control panel tells it what to run,
        # or until the wait times out and it falls back to its own state (PANEL_PLAN).
        self.control_wait = getattr(args, "control_wait", 0.0) if getattr(args, "control_port", 0) else 0.0
        self.waiting_for_panel = self.control_wait > 0
        self.dark_for = None  # how long the boot wait actually lasted
        # Set when the control port opens. Both the boot wait and the uptime reported to the panel
        # count from here, not from process start: this program spends its first seconds building
        # the effect DLL, where a Teensy is ready as soon as it boots. The panel compares that
        # uptime with its own to decide who restarted, so it has to mean the same thing on both.
        self.ready_at = None
        # The Teensy LED firmware, driven from here in place of the control panel (ceiling_link).
        self.ceiling = None
        self.ceiling_session = None    # the Teensy's session id when we last synced with it
        self.ceiling_note = ""
        self.mirror_pause = 0          # > 0 while changes come *from* the ceiling, or a hot reload
        self.teensy_sound = {}         # the Teensy's Visualizer tuning, as last read or sent
        # An effect chosen on the command line goes to the ceiling even if it has been up longer.
        self.ceiling_push_first = bool(args.effect)

        self.analyzer_overrides = list(getattr(args, "analyzer", None) or [])
        self.fixture_map_path = getattr(args, "fixture_map", None)
        self._build_ui()
        if getattr(args, "fixtures", False):
            self.views.setCurrentIndex(1)
        self._load_layout_into_form()
        self._first_build()
        if getattr(args, "teensy", False):
            self.ceiling_port = args.teensy_port
            self.ceiling_check.setChecked(True)     # also takes the Teensy's band stream as the audio
        if args.source not in ("synthetic", "teensy") or (args.source == "teensy" and not self.ceiling):
            self._set_source(args.source)
        if args.set and self.engine:
            self._apply_param_overrides(args.set)
        if self.engine and getattr(args, "color_mode", None) is not None:
            self.color_mode.setCurrentIndex(max(0, min(3, args.color_mode)))
        if self.engine and getattr(args, "palette", None) is not None:
            names = [name for name, _ in self.engine.palettes()]
            chosen = (int(args.palette) if args.palette.isdigit() else
                      next((k for k, n in enumerate(names) if n.lower() == args.palette.lower()), None))
            if chosen is None or not 0 <= chosen < len(names):
                print(f"--palette: no palette '{args.palette}' (have: {', '.join(names)})")
            else:
                self._palette_chosen(chosen)

        self.apply_timer = QtCore.QTimer(singleShot=True, interval=150)
        self.apply_timer.timeout.connect(self.apply_layout)
        self.frame_timer = QtCore.QTimer(interval=8)  # screen updates; LED frames are stepped inside
        self.frame_timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.frame_timer.timeout.connect(self.tick)
        self.frame_timer.start()
        self.watch_timer = QtCore.QTimer(interval=700)
        self.watch_timer.timeout.connect(self.check_sources_changed)
        self.watch_timer.start()

        if getattr(args, "control_port", 0):
            self.control = control_server.ControlServer(args.control_host, args.control_port)
            self.ready_at = time.perf_counter()
            self.statusBar().showMessage(
                f"control socket on {args.control_host}:{args.control_port}", 6000)

    # ---------------------------------------------------------------- remote control
    def handle_command(self, line):
        """One command from the control socket, applied on the Qt thread. See control_server."""
        word, _, rest = line.partition(" ")
        word, rest = word.lower(), rest.strip()
        try:
            return self._dispatch(word, rest)
        finally:
            # Any contact from a panel ends the boot wait, whether it read the state or set it.
            # Ending it after the reply means the first `hello` still reports `waiting 1`.
            if self.waiting_for_panel:
                self._end_boot_wait("a panel took over")

    def _dispatch(self, word, rest):
        if word == "dmxpreview":
            return f"# dmxpreview 1 local {self.fixture_map.frame.hex()}"
        if word == "dmx":
            seq, hits, age, bass, r, g, b = self.engine.dmx_cue()
            color = self.engine.color()
            # Process identity changes on restart; monotonic milliseconds wrap like firmware.
            stamp = int(time.monotonic() * 1000) & 0xffffffff
            return (f"# dmx 1 sim-{id(self):x} {stamp} {seq} {hits} "
                    f"{age:.3f} {bass:.3f} {r:.3f} {g:.3f} {b:.3f} "
                    f"{self.effect_combo.currentIndex()} {color['active']} {self.brightness.value()/100:.3f}")
        if word == "ping":
            return "ok"
        if word == "list":
            return self._describe()
        if word == "hello":
            return self._hello()
        if word == "state":
            return self._state()
        if word == "effect":
            return self._command_effect(rest)
        if word == "trigger":
            # The effect's manual trigger (panel pad B8): "trigger 1 [velocity]" on press, "trigger 0".
            parts = rest.split()
            try:
                down = float(parts[0]) >= 0.5 if parts else True
                velocity = float(parts[1]) if len(parts) > 1 else 1.0
            except ValueError:
                return f"err bad trigger '{rest}' (want: trigger 1 [velocity] | trigger 0)"
            self._set_trigger(down, max(0.0, min(1.0, velocity)))
            return f"ok trigger {1 if down else 0}"
        if word == "save":
            # The panel keeps presets itself; saving live state is the Teensy's job (PANEL_PLAN).
            if self.ceiling is not None:
                self.ceiling.command("save")
                return "ok save sent to the Teensy"
            return "err the simulator has nothing to save to; the Teensy owns 'save'"
        if word == "custompalette":
            parts = rest.split()
            try:
                colors = [int(x, 16) for x in parts[1:] if len(x) == 6]
            except ValueError:
                colors = []
            if len(parts) < 3 or len(colors) != len(parts) - 1 or self.engine is None \
                    or not self.engine.set_custom_palette(parts[0].replace("_", " "), colors):
                return "err custompalette expects <name> and 2-6 RRGGBB colours"
            if self.ceiling is not None:
                self.ceiling.command(f"custompalette {rest}")
            return f"ok custompalette {parts[0].replace('_', ' ')} {len(colors)}"
        if word == "set":
            name, _, value = rest.partition(" ")
            try:
                value = float(value)
            except ValueError:
                return f"err '{value}' is not a number"
            return self._command_set(name.strip(), value)
        return f"err unknown command '{word}'"

    def _end_boot_wait(self, why):
        self.waiting_for_panel = False
        self.dark_for = time.perf_counter() - (self.ready_at or time.perf_counter())
        self.statusBar().showMessage(f"boot wait over after {self.dark_for:.1f}s: {why}", 5000)
        print(f"boot: dark for {self.dark_for:.2f}s, then {why}", flush=True)

    def _command_effect(self, which):
        names = [name for name, _ in self.effects]
        if which.isdigit():
            index = int(which)
        else:
            index = next((i for i, n in enumerate(names) if n.lower() == which.lower()), -1)
        if not 0 <= index < len(names):
            return f"err no such effect '{which}' (have: {', '.join(names)})"
        self._select_effect(index)
        # Changing effect can change the global palette by itself (random colour mode); report it
        # so a panel mirroring the ceiling stays right without re-reading the whole state.
        return f"ok effect {index} {names[index]}\n# report palette {self.engine.color()['palette']}"

    def _command_set(self, name, value):
        if name == "strobe":  # the panel's hold-to-strobe (pad A5)
            self.strobe_check.setChecked(value >= 0.5)
            return f"ok strobe {1 if value >= 0.5 else 0}"
        if name == "strobe_bpm":  # knob K1, reserved on every page
            self.strobe_bpm.setValue(value)  # the spin box clamps to Show's safety range
            return f"ok strobe_bpm {self.strobe_bpm.value():g}"
        if name == "palette":  # the panel's keys
            count = len(self.engine.palettes())
            index = int(round(value))
            if not 0 <= index < count:
                return f"err palette {value:g} out of range 0-{count - 1}"
            self._palette_chosen(index)
            return f"ok palette {index}"
        if name == "color_mode":
            mode = int(round(value))
            if not 0 <= mode < len(COLOR_MODES):
                return f"err color_mode {value:g} out of range 0-{len(COLOR_MODES) - 1}"
            self.color_mode.setCurrentIndex(mode)
            return f"ok color_mode {mode}"
        if name == "color_cycle_s":
            self.color_cycle.setValue(value)  # the spin box clamps to Show's range
            return f"ok color_cycle_s {self.color_cycle.value():g}"
        if name == "brightness":
            self.brightness.setValue(int(round(max(0.0, min(1.0, value)) * 100)))
            return f"ok brightness {value:g}"
        if name.startswith("fx."):
            param = name[3:]
            index = next((k for k, info in enumerate(self.engine.params())
                          if info["name"] == param), None)
            if index is None:
                return f"err '{self.effect_name}' has no parameter '{param}'"
            self._param_changed(index, value)
            self._rebuild_param_controls()
            return f"ok {name} {self.engine.params()[index]['value']:g}"
        if name in dsp.PARAM_INFO:
            if self.ceiling is not None:  # the ceiling runs the real DSP: send it there
                lo, hi, _, _ = dsp.PARAM_INFO[name]
                self._teensy_sound_changed(name, max(lo, min(hi, value)))
                if not isinstance(self.source, sources.PcAudioSource):
                    self._build_dsp_controls()
                    return f"ok {name} {self.teensy_sound[name]:g} (sent to the Teensy)"
            if not isinstance(self.source, sources.PcAudioSource):
                # Only --source pc runs the Visualizer DSP. Keep the value so the panel's sound
                # page works anyway; it is applied if a PC audio source is selected later.
                lo, hi, _, _ = dsp.PARAM_INFO[name]
                self.dsp_overrides[name] = max(lo, min(hi, value))
                return f"ok {name} {self.dsp_overrides[name]:g} (stored; needs --source pc to hear it)"
            self._dsp_param_changed(name, value)
            self._build_dsp_controls()
            return f"ok {name} {value:g}"
        return f"err unknown setting '{name}'"

    def _hello(self):
        """Who this is, and whether the panel's catalog still matches what is running.

        `session` changes on every restart, so a panel that reconnects can tell a brief link
        drop (same session, its mirror is still good) from a device that restarted (new session,
        it must re-read the state rather than push its own).
        """
        return (f"# device simulator | proto {CONTROL_PROTOCOL} | catalog {self.engine.catalog_hash():08x} "
                f"| session {self.session:08x} | uptime {time.perf_counter() - (self.ready_at or self.t0):.1f} "
                f"| waiting {1 if self.waiting_for_panel else 0} "
                f"| effects {len(self.effects)} | leds {self.led_count} | source {self.source.name}")

    def _state(self):
        """Live values only: what the panel mirrors on connect. `list` also describes them."""
        lines = [f"# selected {self.effect_combo.currentIndex()} {self.effect_name}"]
        for info in self.engine.params():
            lines.append(f"# value fx.{info['name']} {info['value']:g}")
        lines.append(f"# value brightness {self.brightness.value() / 100:g}")
        strobe = self.engine.strobe()
        lines.append(f"# value strobe {1 if strobe['on'] else 0}")
        lines.append(f"# value strobe_bpm {strobe['bpm']:g}")
        color = self.engine.color()
        lines.append(f"# value palette {color['palette']}")
        lines.append(f"# value color_mode {color['mode']}")
        lines.append(f"# value color_cycle_s {color['cycle_s']:g}")
        lines.append(f"# active_palette {color['active']} {self.palette_names[color['active']]}")
        for name in dsp.PARAM_INFO:
            lines.append(f"# value {name} {self._sound_value(name):g}")
        lines.append("# saved unsupported")  # the Teensy owns saved state
        lines.append("# end")
        return "\n".join(lines)

    def _describe(self):
        """The `list` reply: everything the panel needs to build its pages (see control_server)."""
        def param(setting, lo, hi, default, step, value, unit, description):
            return (f"# param {setting} {lo:g} {hi:g} {default:g} {step:g} {value:g} "
                    f"| {unit} | {description}")

        extras = self.engine.effect_extras()
        lines = [f"# effect {i} {name} | {description} | trigger {extras[i]['trigger']} "
                 f"| palette {extras[i]['signature_palette']}"
                 for i, (name, description) in enumerate(self.effects)]
        for i, (name, colors) in enumerate(self.engine.palettes()):
            lines.append(f"# palette {i} {name} | " + " ".join(_hex_srgb(c) for c in colors))
        lines.append(f"# selected {self.effect_combo.currentIndex()} {self.effect_name}")
        for info in self.engine.params():
            lines.append(param(f"fx.{info['name']}", info["min"], info["max"], info["default"],
                               info["step"], info["value"], "", info["description"]))
        lines.append(param("brightness", 0, 1, 1, 0, self.brightness.value() / 100, "",
                           "Master brightness, applied after the effect"))
        strobe = self.engine.strobe()
        lines.append(param("strobe", 0, 1, 0, 1, 1 if strobe["on"] else 0, "",
                           "Manual strobe overlay: flashes the whole ceiling over the effect"))
        lines.append(param("strobe_bpm", strobe["min_bpm"], strobe["max_bpm"], 128, 4, strobe["bpm"],
                           "BPM", "Strobe rate; clamped for safety by lc::Show"))
        color = self.engine.color()
        lines.append(param("palette", 0, len(self.palette_names) - 1, 0, 1, color["palette"], "",
                           "Global palette (the keys): recolours what is running"))
        lines.append(param("color_mode", 0, len(COLOR_MODES) - 1, 0, 1, color["mode"], "",
                           "On effect change: 0 effect defaults, 1 hold, 2 random, 3 cycle"))
        lines.append(param("color_cycle_s", 5, 600, 30, 5, color["cycle_s"], "s",
                           "Cycle mode: seconds per palette"))

        # Visualizer tuning: only the PC audio source runs that DSP, but values sent to any other
        # source are kept and applied when one is selected, so the panel's sound page still works.
        sound_live = isinstance(self.source, sources.PcAudioSource) or self.ceiling is not None
        for name, (lo, hi, step, description) in dsp.PARAM_INFO.items():
            lines.append(param(name, lo, hi, dsp.DEFAULT_PARAMS[name], step, self._sound_value(name),
                               SOUND_UNITS.get(name, ""), description))
        lines.append(f"# source {self.source.name}")
        lines.append("# sound live" if sound_live else
                     "# sound stored (the simulator only runs the Visualizer DSP with --source pc)")
        lines.append("# end")
        return "\n".join(lines)

    def _sound_value(self, name):
        """A Visualizer tuning value: the Teensy's when driving it, PC audio's DSP, or a stored one."""
        if self.ceiling is not None and name in self.teensy_sound:
            return self.teensy_sound[name]
        if isinstance(self.source, sources.PcAudioSource):
            return self.source.processor.params[name]
        return self.dsp_overrides.get(name, dsp.DEFAULT_PARAMS[name])

    # ---------------------------------------------------------------- the Teensy (ceiling_link)
    def _set_ceiling(self, on):
        self.strip_tester.stop()
        if on and self.ceiling is None:
            if isinstance(self.source, sources.TeensySource):  # it holds the port the link needs
                self.source.close()
                self.source = sources.SilenceSource()
            self.ceiling = ceiling_link.CeilingLink(self.ceiling_port)
            self.ceiling_session = None
            self.ceiling_adopt_next = False
            self.ceiling_note = "connecting..."
            self._set_source("teensy")
        elif not on and self.ceiling is not None:
            link, self.ceiling = self.ceiling, None
            if isinstance(self.source, ceiling_link.LinkSource):
                self._set_source("silence")
            link.close()
            self.ceiling_note = ""
            self._build_dsp_controls()
        for button in (self.ceiling_save, self.ceiling_adopt, self.ceiling_push):
            button.setEnabled(self.ceiling is not None)
        self._show_ceiling_status()

    def _show_ceiling_status(self):
        if self.ceiling is None:
            text = "off"
        else:
            text = self.ceiling.status + (f"\n{self.ceiling_note}" if self.ceiling_note else "")
        if self.ceiling_status.text() != text:
            self.ceiling_status.setText(text)

    def _send_strip_test(self, command):
        if self.ceiling is None:
            return True, "Preview only · enable Drive the Teensy for real strips"
        if command == "striptest off":
            self.ceiling.command(command)
            return True, "Off · normal effect"
        info = (self.ceiling.device or {}).get("info", {})
        if not self.ceiling.connected or not info:
            return False, "Wait for the Teensy connection, then start the test"
        if info.get("striptest") != "1":
            return False, "Teensy firmware needs the strip-test update"
        expected = {"strips": int(self.layout["strip_count"]),
                    "leds_per_strip": layouts.leds_per_strip(self.layout),
                    "outputs": int(self.layout["outputs"]),
                    "reverse_strips": int(bool(self.layout.get("reverse_strips", False)))}
        if any(str(value) != str(info.get(key)) for key, value in expected.items()):
            return False, "Simulator layout differs from the Teensy; use the matching ceiling layout"
        self.ceiling.command(command)
        return True, f"Testing {self.strip_tester.strip.currentText()} · other strips dark"

    def _forwarding(self):
        return self.ceiling is not None and self.mirror_pause == 0

    def _tell(self, name, value):
        """Send one setting to the ceiling (coalesced to the newest value, like the panel)."""
        if self._forwarding():
            self.ceiling.set(name, value)

    def _forward_effect(self, index):
        """The ceiling selects the effect and gets this window's values for it, in that order."""
        if not self._forwarding():
            return
        self.ceiling.command(f"effect {index}")
        for info in self.engine.params():
            self.ceiling.command(f"set fx.{info['name']} {info['value']:g}")
        color = self.engine.color()
        if color["mode"] == 2:  # random colour: both sides pick; make the ceiling show this one
            self.ceiling.command(f"set palette {color['palette']}")

    def _teensy_sound_changed(self, name, value):
        self.teensy_sound[name] = value
        self._tell(name, value)

    def _drain_ceiling(self):
        link = self.ceiling
        while link.events:
            event = link.events.popleft()
            if event[0] == "sync":
                self._ceiling_synced(event[1])
            elif event[0] == "error":
                if event[1].startswith("err striptest"):
                    self.strip_tester.stop()
                    self.strip_tester.status.setText(event[1])
                self.statusBar().showMessage(f"Teensy: {event[1]}", 6000)
                print(f"teensy: {event[1]}", flush=True)
        self._show_ceiling_status()

    def _ceiling_synced(self, snapshot):
        """The link (re)connected and read the ceiling's state: adopt it or give it ours.

        Whoever has been up longer keeps its state, as between the panel and the ceiling
        (PANEL_PLAN -> Keeping the two in step): a simulator started against a running ceiling shows
        what it is running; a Teensy that was just flashed or plugged in gets this window's state.
        An effect chosen on the command line is always sent.
        """
        info = snapshot.get("info", {})
        restarted = self.ceiling_session is not None and info.get("session") != self.ceiling_session
        if restarted:
            self.strip_tester.stop()
        first = self.ceiling_session is None
        self.ceiling_session = info.get("session")
        teensy_up = float(info.get("uptime") or 0)
        sim_up = time.perf_counter() - self.t0
        if self.ceiling_adopt_next or (teensy_up > sim_up + RESTART_MARGIN_S
                                       and not (first and self.ceiling_push_first)):
            self._adopt_ceiling(snapshot)
            note = "showing the ceiling's state"
        else:
            self._push_to_ceiling()
            note = ("the ceiling restarted: sent it this state" if restarted
                    else "sent this state to the ceiling")
        self.ceiling_adopt_next = self.ceiling_push_first = False
        note += f" (Teensy up {teensy_up:.0f} s, this window {sim_up:.0f} s)"
        if self.engine and info.get("catalog") != f"{self.engine.catalog_hash():08x}":
            note += ("\nThe Teensy's effects differ from effects/src here: reflash it "
                     "(arduino-cli compile --upload --library effects Visualizer)")
        self.ceiling_note = note
        print(f"teensy: {note}", flush=True)
        self._show_ceiling_status()

    def _ceiling_adopt_requested(self):
        if self.ceiling is not None:
            self.ceiling_adopt_next = True
            self.ceiling.pull()

    def _adopt_ceiling(self, snapshot):
        """Show what the ceiling is running, without sending anything back."""
        if not self.engine:
            return
        values = snapshot.get("values", {})
        self.mirror_pause += 1
        try:
            if "color_mode" in values:
                self.color_mode.setCurrentIndex(int(values["color_mode"]))
            if "color_cycle_s" in values:
                self.color_cycle.setValue(values["color_cycle_s"])
            if "palette" in values and 0 <= int(values["palette"]) < len(self.palette_names):
                self._palette_chosen(int(values["palette"]))
            selected = snapshot.get("selected")
            if selected is not None and 0 <= selected < len(self.effects):
                self._select_effect(selected)
            by_name = {info["name"]: k for k, info in enumerate(self.engine.params())}
            for name, value in values.items():
                if name.startswith("fx.") and name[3:] in by_name:
                    self._param_changed(by_name[name[3:]], value)
            self._rebuild_param_controls()
            active = snapshot.get("active_palette")
            if active is not None and self.engine.color()["active"] != active:
                self.engine.set_palette(active)  # e.g. a signature palette kept across a re-select
            self._refresh_color()
            if "brightness" in values:
                self.brightness.setValue(int(round(values["brightness"] * 100)))
            if "strobe_bpm" in values:
                self.strobe_bpm.setValue(values["strobe_bpm"])
            if "strobe" in values:
                self.strobe_check.setChecked(values["strobe"] >= 0.5)
            self.teensy_sound = {name: values[name] for name in dsp.PARAM_INFO if name in values}
            self._build_dsp_controls()
        finally:
            self.mirror_pause -= 1

    def _push_to_ceiling(self):
        """Send everything this window shows, colours first so the colour mode applies to the effect."""
        if not self._forwarding() or not self.engine:
            return
        link, color = self.ceiling, self.engine.color()
        link.command(f"set color_mode {color['mode']}")
        link.command(f"set color_cycle_s {color['cycle_s']:g}")
        link.command(f"set palette {color['palette']}")
        index = self.effect_combo.currentIndex()
        # Selecting the effect the ceiling already runs keeps its colours; step off it first so the
        # colour mode is applied as it was here.
        link.command(f"effect {1 if index == 0 else 0}")
        self._forward_effect(index)
        link.command(f"set brightness {self.brightness.value() / 100:g}")
        link.command(f"set strobe_bpm {self.strobe_bpm.value():g}")
        link.command(f"set strobe {1 if self.strobe_check.isChecked() else 0}")
        for name, value in self.teensy_sound.items():
            link.command(f"set {name} {value:g}")

    # ---------------------------------------------------------------- UI
    def _build_ui(self):
        pg.setConfigOptions(imageAxisOrder="row-major", antialias=True)
        splitter = QtWidgets.QSplitter()
        self.setCentralWidget(splitter)

        self.plot = pg.PlotWidget(background="#000000")
        self.plot.setAspectLocked(True)
        self.plot.invertY(True)
        self.plot.setLabel("bottom", "x", units="cm")
        self.plot.setLabel("left", "y", units="cm")
        self.plot.showGrid(x=True, y=True, alpha=0.08)
        self.image = pg.ImageItem()
        self.plot.addItem(self.image)
        self.room_outline = pg.PlotDataItem(pen=pg.mkPen("#555", width=1, style=QtCore.Qt.PenStyle.DashLine))
        self.strip_lines = pg.PlotDataItem(pen=pg.mkPen("#ffffff30", width=1), connect="pairs")
        self.plot.addItem(self.room_outline)
        self.plot.addItem(self.strip_lines)
        self.views = QtWidgets.QTabWidget()
        self.views.addTab(self.plot, "LED ceiling")
        self.fixture_map = FixtureMap(self.layout["room_cm"], self.fixture_map_path)
        self.views.addTab(self.fixture_map, "Room fixtures")
        splitter.addWidget(self.views)

        panel = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(panel)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(470)
        splitter.addWidget(scroll)
        splitter.setSizes([1010, 490])

        # Audio source
        box, form = self._group(col, "Audio source")
        self.source_combo = QtWidgets.QComboBox()
        self.source_combo.addItems(SOURCE_CHOICES)
        self.source_combo.activated.connect(self._source_chosen)
        self.record_button = QtWidgets.QPushButton("Start recording")
        self.record_button.setEnabled(False)
        self.record_button.clicked.connect(self._toggle_recording)
        form.addRow("Source", self.source_combo)
        form.addRow("", self.record_button)

        # The Teensy LED firmware, driven from here as the control panel would (sim/ceiling_link.py)
        box, form = self._group(col, "Ceiling (Teensy LED firmware)")
        self.ceiling_port = None
        self.ceiling_check = QtWidgets.QCheckBox("Drive the Teensy (stands in for the Potato)")
        self.ceiling_check.setToolTip("Every effect, parameter, colour, strobe and sound change made here (or by a "
                                      "panel on the control port) is sent to the ceiling, and its band stream "
                                      "becomes the audio source, so this window mirrors the lights")
        self.ceiling_check.toggled.connect(self._set_ceiling)
        self.ceiling_status = QtWidgets.QLabel("off", wordWrap=True)
        self.ceiling_status.setStyleSheet("color: #888")
        ceiling_buttons = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(ceiling_buttons)
        row.setContentsMargins(0, 0, 0, 0)
        self.ceiling_save = QtWidgets.QPushButton("Save on Teensy")
        self.ceiling_save.setToolTip("Store the live state in the Teensy's EEPROM, so the ceiling boots into it")
        self.ceiling_save.clicked.connect(lambda: self.ceiling and self.ceiling.command("save"))
        self.ceiling_adopt = QtWidgets.QPushButton("Show its state")
        self.ceiling_adopt.setToolTip("Read what the ceiling is running and show it here")
        self.ceiling_adopt.clicked.connect(self._ceiling_adopt_requested)
        self.ceiling_push = QtWidgets.QPushButton("Send this state")
        self.ceiling_push.setToolTip("Send everything shown here to the ceiling")
        self.ceiling_push.clicked.connect(self._push_to_ceiling)
        for button in (self.ceiling_save, self.ceiling_adopt, self.ceiling_push):
            button.setEnabled(False)
            row.addWidget(button)
        form.addRow(self.ceiling_check)
        form.addRow(self.ceiling_status)
        form.addRow(ceiling_buttons)
        self.strip_tester = StripTester(lambda: self.layout, self._send_strip_test)
        col.addWidget(self.strip_tester)

        # PC audio processing (only shown for the PC audio source)
        self.dsp_box, self.dsp_form = self._group(col, "PC audio processing (numpy port of the Visualizer chain)")
        self.dsp_box.hide()

        # Layout
        box, form = self._group(col, "Layout")
        self.layout_combo = QtWidgets.QComboBox()
        self._refresh_layout_list()
        self.layout_combo.activated.connect(self._layout_chosen)
        buttons = QtWidgets.QHBoxLayout()
        save = QtWidgets.QPushButton("Save")
        save.clicked.connect(lambda: self._save_layout(self.layout_path))
        save_as = QtWidgets.QPushButton("Save as...")
        save_as.clicked.connect(self._save_layout_as)
        make_default = QtWidgets.QPushButton("Make default")
        make_default.setToolTip("Open this layout when no --layout is given (sim/layouts/default.json)")
        make_default.clicked.connect(self._make_default_layout)
        buttons.addWidget(save)
        buttons.addWidget(save_as)
        buttons.addWidget(make_default)
        form.addRow("File", self.layout_combo)
        form.addRow("", buttons)
        self.fields = {}
        self._field(form, "name", "Name", QtWidgets.QLineEdit())
        self._field(form, "room_w", "Room width (cm)", self._spin(50, 3000, 0))
        self._field(form, "room_h", "Room depth (cm)", self._spin(50, 3000, 0))
        self._field(form, "strip_count", "Strips", self._spin(1, 200, 0))
        self._field(form, "strip_length_m", "Strip length (m)", self._spin(0.1, 20, 2, 0.1))
        self._field(form, "leds_per_m", "LEDs per metre", self._spin(1, 240, 0))
        self._field(form, "spacing_cm", "Strip spacing (cm)", self._spin(0, 500, 1, 0.5))
        axis = QtWidgets.QComboBox()
        axis.addItems(["horizontal", "vertical"])
        self._field(form, "axis", "Strips run", axis)
        self._field(form, "serpentine", "Serpentine wiring", QtWidgets.QCheckBox())
        reverse_strips = QtWidgets.QCheckBox()
        reverse_strips.setToolTip("Strip 0 (the first one wired) is on the right for strips that run "
                                  "vertically, at the bottom for horizontal ones")
        self._field(form, "reverse_strips", "Wiring starts at far strip", reverse_strips)
        reverse_along = QtWidgets.QCheckBox()
        reverse_along.setToolTip("Data enters each strip at its bottom end (vertical strips) or right "
                                 "end (horizontal), as drawn here")
        self._field(form, "reverse_along", "Data enters at far end", reverse_along)
        self._field(form, "outputs", "Data outputs", self._spin(1, 64, 0))
        self._field(form, "watts_per_led", "Watts per LED (full white)", self._spin(0.01, 5, 3, 0.01))
        self._field(form, "volts", "Supply volts", self._spin(1, 48, 1))

        # Diffuser / view
        box, form = self._group(col, "Diffuser and view")
        self._field(form, "diffuser_enabled", "Diffuser", QtWidgets.QCheckBox())
        self._field(form, "depth_cm", "Depth, LEDs to diffuser (cm)", self._spin(0.5, 100, 1, 0.5))
        self._field(form, "blur_cm", "Material scatter (cm)", self._spin(0, 20, 1, 0.5))
        self.exposure = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.exposure.setRange(-300, 300)  # log2 exposure x 100
        self.exposure.setToolTip("Screen exposure only; a monitor can't show real LED brightness")
        self.exposure_label = QtWidgets.QLabel()
        self.exposure.valueChanged.connect(self._exposure_changed)
        form.addRow("Exposure", self._with_label(self.exposure, self.exposure_label))
        self.show_strips = QtWidgets.QCheckBox("Show strip lines and room outline")
        self.show_strips.setChecked(True)
        self.show_strips.toggled.connect(self._update_overlay_visibility)
        form.addRow("", self.show_strips)

        # Effect
        box, form = self._group(col, "Effect")
        self.effect_combo = QtWidgets.QComboBox()
        self.effect_combo.activated.connect(self._effect_chosen)
        self.effect_description = QtWidgets.QLabel(wordWrap=True)
        self.effect_description.setStyleSheet("color: #888")
        self.brightness = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.brightness.setRange(0, 100)
        self.brightness.setValue(100)
        self.brightness_label = QtWidgets.QLabel()
        self.brightness.valueChanged.connect(lambda v: self.brightness_label.setText(f"{v}%"))
        self.brightness.valueChanged.connect(lambda v: self._tell("brightness", v / 100))
        self.brightness_label.setText("100%")
        self.preset_combo = QtWidgets.QComboBox()
        self.preset_combo.setToolTip("Saved parameter sets for this effect (sim/presets/)")
        self.preset_combo.activated.connect(self._preset_chosen)
        save_preset = QtWidgets.QPushButton("Save preset...")
        save_preset.clicked.connect(self._save_preset)
        to_panel = QtWidgets.QPushButton("To pad...")
        to_panel.setToolTip("Save these values into one of the control panel's three pad slots "
                            "for this effect (Control/presets/)")
        to_panel.clicked.connect(self._save_panel_preset)
        # Manual strobe (lc::Show overlay; control panel pad A5 / knob K1), first so it's easy to hit
        self.strobe_check = QtWidgets.QPushButton("Strobe")
        self.strobe_check.setCheckable(True)
        self.strobe_check.setToolTip("Full-ceiling flashes over whatever effect is playing (click to toggle)")
        self.strobe_check.setStyleSheet("QPushButton:checked { background: #e8e8e8; color: #000; font-weight: bold; }")
        self.strobe_check.toggled.connect(self._strobe_toggled)
        self.strobe_bpm = QtWidgets.QDoubleSpinBox()
        self.strobe_bpm.setRange(40, 1000)  # lc::Show kMinStrobeBpm..kMaxStrobeBpm
        self.strobe_bpm.setDecimals(0)
        self.strobe_bpm.setSingleStep(4)
        self.strobe_bpm.setValue(128)
        self.strobe_bpm.setSuffix(" BPM")
        self.strobe_bpm.setToolTip("Strobe rate; arrows or scroll step 4 BPM, PgUp/PgDn step 40; type any value")
        self.strobe_bpm.valueChanged.connect(self._strobe_bpm_changed)
        strobe_row = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(strobe_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.strobe_check)
        row.addWidget(self.strobe_bpm)
        row.addStretch(1)
        form.addRow("", strobe_row)

        # Colour (lc::Show): the global palette, what happens on effect change, and what is showing.
        self.palette_names = []
        self.palette_combo = QtWidgets.QComboBox()
        self.palette_combo.setIconSize(QtCore.QSize(64, 12))
        self.palette_combo.setToolTip("Global palette (the control panel's keys). Choosing one recolours "
                                      "whatever is running, signature effects included")
        self.palette_combo.activated.connect(self._palette_chosen)
        self.color_mode = QtWidgets.QComboBox()
        self.color_mode.addItems(COLOR_MODES)
        self.color_mode.setToolTip("What happens on effect change. Defaults: effects with their own palette "
                                   "use it. Hold: the global palette stays. Random: a new palette each "
                                   "change. Cycle: the next palette every so many seconds")
        self.color_mode.currentIndexChanged.connect(self._color_mode_changed)
        self.color_cycle = QtWidgets.QDoubleSpinBox()
        self.color_cycle.setRange(5, 600)  # lc::Show kMinCycleS..kMaxCycleS
        self.color_cycle.setDecimals(0)
        self.color_cycle.setSingleStep(5)
        self.color_cycle.setValue(30)
        self.color_cycle.setSuffix(" s")
        self.color_cycle.setToolTip("Cycle mode: seconds per palette")
        self.color_cycle.valueChanged.connect(self._color_cycle_changed)
        color_row = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(color_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.palette_combo, 1)
        row.addWidget(self.color_mode)
        row.addWidget(self.color_cycle)
        form.addRow("Colour", color_row)
        self.active_palette_label = QtWidgets.QLabel()
        self.active_palette_label.setStyleSheet("color: #888")
        form.addRow("", self.active_palette_label)

        form.addRow("Effect", self.effect_combo)
        form.addRow("", self.effect_description)
        # The effect's manual trigger (control panel pad B8): held while the mouse is down.
        self.trigger_button = QtWidgets.QPushButton("Trigger")
        self.trigger_button.setToolTip("The effect's pad B8 trigger: press and hold like the pad")
        self.trigger_button.pressed.connect(lambda: self._set_trigger(True, 1.0))
        self.trigger_button.released.connect(lambda: self._set_trigger(False))
        form.addRow("Pad B8", self.trigger_button)
        preset_buttons = QtWidgets.QWidget()
        preset_row = QtWidgets.QHBoxLayout(preset_buttons)
        preset_row.setContentsMargins(0, 0, 0, 0)
        preset_row.addWidget(self.preset_combo, 1)
        preset_row.addWidget(save_preset)
        preset_row.addWidget(to_panel)
        form.addRow("Preset", preset_buttons)
        form.addRow("Master brightness", self._with_label(self.brightness, self.brightness_label))

        self.param_form = form
        self.param_rows_start = form.rowCount()

        # Audio features (what effects receive besides the bands)
        box, vbox = self._group(col, "Audio features (lc::AudioFeatures)", QtWidgets.QVBoxLayout)
        self.features_label = QtWidgets.QLabel()
        self.features_label.setStyleSheet("font-family: Consolas, monospace;")
        vbox.addWidget(self.features_label)

        # Numbers
        box, vbox = self._group(col, "Design numbers", QtWidgets.QVBoxLayout)
        self.stats = QtWidgets.QLabel()
        self.stats.setStyleSheet("font-family: Consolas, monospace;")
        self.stats.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        vbox.addWidget(self.stats)

        # Build
        box, vbox = self._group(col, "Effect build (hot reload)", QtWidgets.QVBoxLayout)
        self.build_status = QtWidgets.QLabel(wordWrap=True)
        self.build_errors = QtWidgets.QPlainTextEdit(readOnly=True)
        self.build_errors.setStyleSheet("font-family: Consolas, monospace; color: #e66")
        self.build_errors.setMinimumHeight(160)
        self.build_errors.hide()
        vbox.addWidget(self.build_status)
        vbox.addWidget(self.build_errors)
        col.addStretch()

        self._exposure_changed(self.exposure.value())

    def _group(self, parent_layout, title, layout_type=QtWidgets.QFormLayout):
        box = QtWidgets.QGroupBox(title)
        inner = layout_type(box)
        parent_layout.addWidget(box)
        return box, inner

    @staticmethod
    def _spin(lo, hi, decimals, step=1.0):
        spin = QtWidgets.QDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setDecimals(decimals)
        spin.setSingleStep(step)
        return spin

    @staticmethod
    def _with_label(widget, label):
        holder = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        label.setFixedWidth(55)
        row.addWidget(widget)
        row.addWidget(label)
        return holder

    @staticmethod
    def _with_widget(widget, extra):
        holder = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(widget, 1)
        row.addWidget(extra)
        return holder

    def _field(self, form, key, label, widget):
        self.fields[key] = widget
        form.addRow(label, widget)
        if isinstance(widget, QtWidgets.QDoubleSpinBox):
            widget.valueChanged.connect(self._form_changed)
        elif isinstance(widget, QtWidgets.QCheckBox):
            widget.toggled.connect(self._form_changed)
        elif isinstance(widget, QtWidgets.QComboBox):
            widget.currentIndexChanged.connect(self._form_changed)
        elif isinstance(widget, QtWidgets.QLineEdit):
            widget.textChanged.connect(self._form_changed)

    # ---------------------------------------------------------------- layout
    def _refresh_layout_list(self):
        self.layout_combo.blockSignals(True)
        self.layout_combo.clear()
        self.layout_files = sorted(layouts.LAYOUT_DIR.glob("*.json"))
        self.layout_combo.addItems([p.name for p in self.layout_files])
        if self.layout_path in self.layout_files:
            self.layout_combo.setCurrentIndex(self.layout_files.index(self.layout_path))
        self.layout_combo.blockSignals(False)

    def _load_layout_into_form(self):
        lay, f = self.layout, self.fields
        for w in f.values():
            w.blockSignals(True)
        f["name"].setText(lay["name"])
        f["room_w"].setValue(lay["room_cm"][0])
        f["room_h"].setValue(lay["room_cm"][1])
        for key in ("strip_count", "strip_length_m", "leds_per_m", "spacing_cm", "outputs", "watts_per_led", "volts"):
            f[key].setValue(lay[key])
        f["axis"].setCurrentText(lay["axis"])
        f["serpentine"].setChecked(lay["serpentine"])
        f["reverse_strips"].setChecked(bool(lay.get("reverse_strips")))
        f["reverse_along"].setChecked(bool(lay.get("reverse_along")))
        f["diffuser_enabled"].setChecked(lay["diffuser"]["enabled"])
        f["depth_cm"].setValue(lay["diffuser"]["depth_cm"])
        f["blur_cm"].setValue(lay["diffuser"]["blur_cm"])
        for w in f.values():
            w.blockSignals(False)

    def _form_changed(self, *_):
        lay, f = self.layout, self.fields
        lay["name"] = f["name"].text()
        lay["room_cm"] = [f["room_w"].value(), f["room_h"].value()]
        for key in ("strip_count", "leds_per_m", "outputs"):
            lay[key] = int(f[key].value())
        for key in ("strip_length_m", "spacing_cm", "watts_per_led", "volts"):
            lay[key] = f[key].value()
        lay["axis"] = f["axis"].currentText()
        lay["serpentine"] = f["serpentine"].isChecked()
        lay["reverse_strips"] = f["reverse_strips"].isChecked()
        lay["reverse_along"] = f["reverse_along"].isChecked()
        lay["diffuser"] = {"enabled": f["diffuser_enabled"].isChecked(), "depth_cm": f["depth_cm"].value(),
                           "blur_cm": f["blur_cm"].value()}
        self.apply_timer.start()

    def _layout_chosen(self, index):
        self.layout_path = self.layout_files[index]
        self.layout = layouts.load(self.layout_path)
        self._load_layout_into_form()
        self.apply_layout()

    def _save_layout(self, path):
        layouts.save(path, self.layout)
        self.layout_path = pathlib.Path(path).resolve()
        self._refresh_layout_list()
        self.statusBar().showMessage(f"Saved {self.layout_path.name}", 4000)

    def _make_default_layout(self):
        path = layouts.LAYOUT_DIR / "default.json"
        layouts.save(path, self.layout)
        self._refresh_layout_list()
        self.statusBar().showMessage(f"{path.name} is now the simulator's default layout", 5000)

    def _save_layout_as(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save layout", str(layouts.LAYOUT_DIR), "Layout (*.json)")
        if path:
            self._save_layout(path)

    def apply_layout(self):
        if not self.engine:
            return
        self.strip_tester.reload_layout()
        lay = self.layout
        try:
            self.led_count = self.engine.set_grid(layouts.grid_config(lay))
        except ValueError as e:
            self.statusBar().showMessage(str(e), 5000)
            return
        self.xy, self.strip_of, self.output_of = self.engine.led_info()
        slowest = max(layouts.data_timing(np.bincount(self.output_of, minlength=lay["outputs"])),
                      key=lambda row: row[1])
        self.led_fps = self.led_fps_arg or min(slowest[2], LED_FPS_CAP)
        d = lay["diffuser"]
        self.renderer.configure(self.xy, layouts.pitch_cm(lay), lay["spacing_cm"], d["enabled"], d["depth_cm"],
                                d["blur_cm"])
        w, h = lay["room_cm"]
        self.room_outline.setData([0, w, w, 0, 0], [0, 0, h, h, 0])
        n = layouts.leds_per_strip(lay)
        starts = self.xy[0::n]
        ends = self.xy[n - 1::n]
        pairs = np.empty((2 * len(starts), 2), np.float32)
        pairs[0::2], pairs[1::2] = starts, ends
        self.strip_lines.setData(pairs[:, 0], pairs[:, 1])
        self.plot.setRange(xRange=(0, w), yRange=(0, h), padding=0.03)
        self.history.clear()

    def _update_overlay_visibility(self, visible):
        self.room_outline.setVisible(visible)
        self.strip_lines.setVisible(visible)

    def _exposure_changed(self, value):
        self.exposure_value = 2 ** (value / 100)
        self.exposure_label.setText(f"x{self.exposure_value:.2f}")

    # ---------------------------------------------------------------- effects / engine
    def _first_build(self):
        self.build_status.setText("Building effects...")
        QtWidgets.QApplication.processEvents()
        native.remove_stale_builds()
        self.source_mtime = native.newest_source_mtime()
        started = time.perf_counter()
        try:
            path, warnings = native.build()
        except native.BuildError as e:
            self._show_build_error(str(e))
            return
        self._install_engine(path, warnings, time.perf_counter() - started)

    def check_sources_changed(self):
        if self.build_result is not None:
            result, self.build_result = self.build_result, None
            self.building = False
            if isinstance(result, native.BuildError):
                self._show_build_error(str(result))
            else:
                self._install_engine(*result)
            return
        if self.building:
            return
        mtime = native.newest_source_mtime()
        if mtime <= self.source_mtime:
            return
        self.source_mtime = mtime
        self.building = True
        self.build_status.setText("Source changed; rebuilding...")

        def work():
            started = time.perf_counter()
            try:
                path, warnings = native.build()
                self.build_result = (path, warnings, time.perf_counter() - started)
            except native.BuildError as e:
                self.build_result = e

        threading.Thread(target=work, daemon=True).start()

    def _show_build_error(self, message):
        running = "previous build still running" if self.engine else "no effects loaded"
        self.build_status.setText(f"<b style='color:#e66'>Build failed</b> ({running})")
        self.build_errors.setPlainText(message)
        self.build_errors.show()

    def _install_engine(self, path, warnings, seconds):
        # A hot reload re-selects the effect and colours here; the ceiling already has them.
        self.mirror_pause += 1
        try:
            self._load_engine(path, warnings, seconds)
        finally:
            self.mirror_pause -= 1

    def _load_engine(self, path, warnings, seconds):
        try:
            engine = native.Engine(path)
        except (OSError, native.BuildError) as e:
            self._show_build_error(f"Could not load {path.name}: {e}")
            return
        old, self.engine = self.engine, engine
        self.renderer.native = engine  # the image drawing lives in the same DLL
        for item in self.analyzer_overrides:  # a fresh DLL has default tuning: reapply --analyzer
            name, _, value = item.partition("=")
            try:
                engine.set_analyzer_param(name.strip(), float(value))
            except (KeyError, ValueError) as e:
                print(f"--analyzer {item}: {e}")
        names = [name for name, _ in engine.effects()]
        self.effects = engine.effects()
        self.effect_combo.blockSignals(True)
        self.effect_combo.clear()
        self.effect_combo.addItems(names)
        self.effect_combo.blockSignals(False)
        self.apply_layout()
        palettes = engine.palettes()
        chosen = self.palette_combo.currentIndex()
        self.palette_names = [name for name, _ in palettes]
        self.palette_combo.blockSignals(True)
        self.palette_combo.clear()
        for name, colors in palettes:
            self.palette_combo.addItem(_palette_icon(colors), name)
        self.palette_combo.blockSignals(False)
        # Carry the colour across a hot reload: mode and chosen palette first, so selecting the
        # effect applies the same rule it did before.
        engine.set_color_mode(self.color_mode.currentIndex())
        engine.set_color_cycle_s(self.color_cycle.value())
        if 0 <= chosen < len(palettes):
            engine.set_palette(chosen)
        index = names.index(self.effect_name) if self.effect_name in names else 0
        self._select_effect(index)
        engine.set_strobe(self.strobe_check.isChecked())  # carry the strobe across a hot reload
        engine.set_strobe_bpm(self.strobe_bpm.value())
        if old:
            old.close()
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.build_status.setText(f"Loaded build from {stamp} ({seconds:.1f} s)"
                                  + (" with warnings" if warnings else ""))
        self.build_errors.setPlainText(warnings)
        self.build_errors.setVisible(bool(warnings))

    def _palette_chosen(self, index):
        if self.engine:
            self.engine.set_palette(index)
            self._refresh_color()
            self._tell("palette", index)

    def _color_mode_changed(self, mode):
        if self.engine:
            self.engine.set_color_mode(mode)
            self._refresh_color()
            self._tell("color_mode", mode)

    def _color_cycle_changed(self, seconds):
        if self.engine:
            self.engine.set_color_cycle_s(seconds)
            self._tell("color_cycle_s", seconds)

    def _refresh_color(self):
        """Show the chosen palette in the combo, and what the effect is actually drawing with."""
        if not self.engine or not self.palette_names:
            return
        color = self.engine.color()
        if self.palette_combo.currentIndex() != color["palette"]:
            self.palette_combo.blockSignals(True)
            self.palette_combo.setCurrentIndex(color["palette"])
            self.palette_combo.blockSignals(False)
        own = color["active"] != color["palette"]
        text = f"showing {self.palette_names[color['active']]}" + (" (the effect's own palette)" if own else "")
        if self.active_palette_label.text() != text:
            self.active_palette_label.setText(text)

    def _set_trigger(self, down, velocity=1.0):
        if self.engine:
            self.engine.set_trigger(down, velocity)
        if self._forwarding():  # a command, not a setting: press and release must both arrive
            self.ceiling.command(f"trigger 1 {velocity:.2f}" if down else "trigger 0")

    def _strobe_toggled(self, on):
        if self.engine:
            self.engine.set_strobe(on)
        self._tell("strobe", 1 if on else 0)

    def _strobe_bpm_changed(self, bpm):
        if self.engine:
            self.engine.set_strobe_bpm(bpm)
        self._tell("strobe_bpm", bpm)

    def _effect_chosen(self, index):
        self._select_effect(index)

    def _select_effect(self, index):
        self.engine.select_effect(index)
        self.effect_name, description = self.effects[index]
        self.effect_combo.setCurrentIndex(index)
        self.effect_description.setText(description)
        label = self.engine.effect_extras()[index]["trigger"]
        self.trigger_button.setText(label or "no trigger")
        self.trigger_button.setEnabled(bool(label))
        self._refresh_color()
        memory = self.param_memory[self.effect_name]
        for k, info in enumerate(self.engine.params()):
            if info["name"] in memory:
                self.engine.set_param(k, memory[info["name"]])
        self._rebuild_param_controls()
        self._refresh_presets()
        self._forward_effect(index)

    def _rebuild_param_controls(self):
        while self.param_form.rowCount() > self.param_rows_start:
            self.param_form.removeRow(self.param_rows_start)
        for k, info in enumerate(self.engine.params()):
            control = ParamControl(k, info)
            control.changed.connect(self._param_changed)
            label = QtWidgets.QLabel(info["name"])
            label.setToolTip(info["description"])
            self.param_form.addRow(label, control)

    def _apply_param_overrides(self, items):
        """--set NAME=VALUE options for the starting effect."""
        by_name = {info["name"]: k for k, info in enumerate(self.engine.params())}
        for item in items:
            name, _, value = item.partition("=")
            name = name.strip()
            if name not in by_name:
                print(f"--set: '{self.effect_name}' has no parameter '{name}' (has: {', '.join(by_name)})")
                continue
            self._param_changed(by_name[name], float(value))
        self._rebuild_param_controls()

    def _param_changed(self, index, value):
        applied = self.engine.set_param(index, value)
        name = self.engine.params()[index]["name"]
        self.param_memory[self.effect_name][name] = applied
        self._tell(f"fx.{name}", applied)

    # ---------------------------------------------------------------- presets
    def _refresh_presets(self):
        self.presets = presets.list_for(self.effect_name)
        # The control panel's pad slots for this effect, so they can be loaded here too.
        for slot, name in presets.panel_slots(self.effect_name):
            values = presets.load_panel_slot(self.effect_name, slot)
            if values:
                self.presets.append(dict(name=f"pad {slot}: {name}", params=values))
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItem("(current settings)")
        self.preset_combo.addItems([p["name"] for p in self.presets])
        self.preset_combo.blockSignals(False)

    def _save_panel_preset(self):
        slots = presets.panel_slots(self.effect_name)
        labels = [f"Slot {slot}: {name}" if name else f"Slot {slot}: empty" for slot, name in slots]
        choice, ok = QtWidgets.QInputDialog.getItem(
            self, "Save to a control panel pad",
            f"Pad slot for '{self.effect_name}' (overwrites what is there):", labels, 0, False)
        if not ok:
            return
        slot = slots[labels.index(choice)][0]
        values = {info["name"]: info["value"] for info in self.engine.params()}
        path = presets.save_to_panel(self.effect_name, slot, values)
        self._refresh_presets()
        self.statusBar().showMessage(f"pad slot {slot} saved to {path.relative_to(ROOT)}", 6000)

    def _preset_chosen(self, index):
        if index == 0:
            return
        preset = self.presets[index - 1]
        by_name = {info["name"]: k for k, info in enumerate(self.engine.params())}
        skipped = []
        for name, value in preset["params"].items():
            if name in by_name:
                self.param_memory[self.effect_name][name] = self.engine.set_param(by_name[name], value)
                self._tell(f"fx.{name}", self.param_memory[self.effect_name][name])
            else:
                skipped.append(name)
        self._rebuild_param_controls()
        note = f" (ignored unknown: {', '.join(skipped)})" if skipped else ""
        self.statusBar().showMessage(f"Loaded preset '{preset['name']}'{note}", 5000)

    def _save_preset(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "Save preset", f"Preset name for {self.effect_name}:")
        if not ok or not name.strip():
            return
        values = {info["name"]: info["value"] for info in self.engine.params()}
        path = presets.save(self.effect_name, name.strip(), values)
        self._refresh_presets()
        self.preset_combo.setCurrentIndex(1 + [p["name"] for p in self.presets].index(name.strip()))
        self.statusBar().showMessage(f"Saved {path.relative_to(ROOT)}", 5000)

    # ---------------------------------------------------------------- audio source
    def _source_chosen(self, index):
        if index < len(SOURCE_KEYS):
            self._set_source(SOURCE_KEYS[index])
        else:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open recording", str(RECORDINGS), "Recording (*.npz)")
            if path:
                self._set_source(path)
            else:
                self._sync_source_combo()

    def _set_source(self, spec):
        try:
            if spec == "synthetic":
                new = sources.SyntheticSource()
            elif spec == "silence":
                new = sources.SilenceSource()
            elif spec == "teensy":
                # Driving the ceiling, the link holds the port and already carries its band frames.
                new = ceiling_link.LinkSource(self.ceiling) if self.ceiling else sources.TeensySource()
            elif spec == "pc":
                new = sources.PcAudioSource()
            else:
                new = sources.RecordingSource(spec)
        except (Exception, SystemExit) as e:  # find_port() exits when no Teensy is attached
            QtWidgets.QMessageBox.warning(self, "Audio source", f"Could not open {spec}: {e}")
            self._sync_source_combo()
            return
        self.source.close()
        self.source = new
        if isinstance(new, sources.PcAudioSource):  # apply anything the panel sent earlier
            for name, value in self.dsp_overrides.items():
                new.processor.set_param(name, value)
        self._sync_source_combo()
        self._build_dsp_controls()

    def _sync_source_combo(self):
        kinds = {sources.SyntheticSource: 0, sources.SilenceSource: 1, sources.TeensySource: 2,
                 ceiling_link.LinkSource: 2, sources.PcAudioSource: 3}
        self.source_combo.setCurrentIndex(kinds.get(type(self.source), len(SOURCE_KEYS)))
        is_teensy = isinstance(self.source, (sources.TeensySource, ceiling_link.LinkSource))
        self.record_button.setEnabled(is_teensy)
        self.record_button.setText("Start recording")

    def _build_dsp_controls(self):
        while self.dsp_form.rowCount():
            self.dsp_form.removeRow(0)
        if self.ceiling is not None and not isinstance(self.source, sources.PcAudioSource):
            # Driving the ceiling: these go to the Teensy, whose sketch runs the real chain.
            self.dsp_box.setTitle("Teensy audio processing (Visualizer.ino, sent to the ceiling)")
            for k, (name, (lo, hi, step, description)) in enumerate(dsp.PARAM_INFO.items()):
                info = dict(name=name, description=description, min=lo, max=hi, step=step,
                            value=self.teensy_sound.get(name, dsp.DEFAULT_PARAMS[name]))
                control = ParamControl(k, info)
                control.changed.connect(lambda _, value, name=name: self._teensy_sound_changed(name, value))
                label = QtWidgets.QLabel(name)
                label.setToolTip(description)
                self.dsp_form.addRow(label, control)
            self.dsp_box.show()
            return
        self.dsp_box.setTitle("PC audio processing (numpy port of the Visualizer chain)")
        if not isinstance(self.source, sources.PcAudioSource):
            self.dsp_box.hide()
            return
        processor = self.source.processor
        note = QtWidgets.QLabel(f"{self.source.device_name}, {processor.fs:.0f} Hz. A reference: no analog front end "
                                "or ADC, levels relative to digital full scale. Same defaults as the Teensy.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #888")
        self.dsp_form.addRow(note)
        for k, (name, (lo, hi, step, description)) in enumerate(dsp.PARAM_INFO.items()):
            info = dict(name=name, description=description, value=processor.params[name], min=lo, max=hi, step=step)
            control = ParamControl(k, info)
            control.changed.connect(lambda _, value, name=name: self._dsp_param_changed(name, value))
            label = QtWidgets.QLabel(name)
            label.setToolTip(description)
            self.dsp_form.addRow(label, control)
        self.dsp_box.show()

    def _dsp_param_changed(self, name, value):
        with self.source._lock:  # the capture callback runs the processor on another thread
            self.source.processor.set_param(name, value)

    def _toggle_recording(self):
        if self.record_button.text() == "Start recording":
            self.source.start_recording()
            self.record_button.setText("Stop and save recording")
            return
        RECORDINGS.mkdir(exist_ok=True)
        path = RECORDINGS / f"rec_{datetime.datetime.now():%Y%m%d_%H%M%S}.npz"
        count = self.source.stop_recording(path)
        self.record_button.setText("Start recording")
        self.statusBar().showMessage(f"Saved {count} frames to {path.relative_to(ROOT)}", 6000)

    # ---------------------------------------------------------------- frame loop
    def tick(self):
        if self.control is not None:
            self.control.drain(self.handle_command)
        if self.ceiling is not None:
            self._drain_ceiling()
        if not self.engine or not hasattr(self, "xy"):
            return
        now = time.perf_counter()
        t = now - self.t0
        # Two clocks, as on the ceiling (lc::Show): every audio frame produced since the last tick...
        # A source with a vocal estimate (PC audio) adds it as a fifth element.
        for left, right, ref, audio_dt, *vocal in self.source.new_frames(t):
            self.engine.push_audio(audio_dt, left, right, ref, vocal[0] if vocal else None)
            self.audio_frames += 1
        # ...then LED frames at the LED rate, independent of the audio and of this screen's rate.
        led_dt = 1.0 / self.led_fps
        if self.led_t is None or t - self.led_t > LED_CATCHUP_S:
            self.led_t = t - led_dt
        brightness = self.brightness.value() / 100
        total, steps = None, 0
        while self.led_t + led_dt <= t:
            self.led_t += led_dt
            frame = self.engine.render_frame(self.led_t, led_dt, brightness)
            if total is None:
                total = frame.astype(np.float32)
            else:
                total += frame
            steps += 1
            features = self.engine.features()
            if features["onset"]:
                self.onset_flash = now
            if features["bass_hit"]:
                self.bass_flash = now
            self.last_features = features
        if not steps:
            return
        self.led_frames += steps
        rgb = total / steps  # the screen can't show every LED frame; show what the eye would average
        rgb = self.strip_tester.preview(rgb)
        if self.waiting_for_panel:
            waited = now - (self.ready_at or now)
            # A connected but silent panel is about to speak; lighting up now would only be
            # undone a moment later, which is the jolt this wait exists to avoid.
            connected = self.control is not None and self.control.clients > 0
            limit = self.control_wait + (BOOT_WAIT_GRACE_S if connected else 0.0)
            if waited > limit:
                self._end_boot_wait(f"no panel answered within {limit:g}s; running its own state")
            else:
                rgb = np.zeros_like(rgb)   # dark until a panel answers

        lay = self.layout
        duty = rgb.sum(axis=1) / (3 * 255.0)
        watts = float(duty.sum()) * lay["watts_per_led"]
        line_amps = np.bincount(self.output_of, weights=duty, minlength=lay["outputs"]) * lay["watts_per_led"] / lay["volts"]
        self.history.append((now, watts, float(line_amps.max())))
        while self.history and now - self.history[0][0] > HISTORY_S:
            self.history.popleft()

        img = self.renderer.render(rgb, self.exposure_value)
        self.image.setImage(img, autoLevels=False, levels=(0, 255))
        self.image.setRect(QtCore.QRectF(*self.renderer.rect))
        self.fixture_map.advance(self._dispatch("dmx", ""), img, self.renderer.rect, lay["room_cm"])

        if self.frames % 3 == 0:
            self._update_features(self.last_features, now)

        self.frames += 1
        if now - self.fps_mark[0] >= 0.5:
            span = now - self.fps_mark[0]
            self.fps = (self.frames - self.fps_mark[1]) / span
            self.led_rate = (self.led_frames - self.fps_mark[2]) / span
            self.audio_rate = (self.audio_frames - self.fps_mark[3]) / span
            self.fps_mark = (now, self.frames, self.led_frames, self.audio_frames)
            self._update_stats(watts, line_amps)

    def _update_features(self, f, now):
        def finite(value, fallback=0.0):
            """Keep a bad native/audio feature from taking down the UI."""
            return float(value) if np.isfinite(value) else fallback

        def bar(value, width=20):
            value = finite(value)
            filled = int(round(np.clip(value, 0, 1) * width))
            return "#" * filled + "." * (width - filled)

        def rise(value):
            return f"{finite(value):+.2f}"

        onset_lit = now - self.onset_flash < 0.15
        bass_lit = now - self.bass_flash < 0.15
        self.features_label.setText("\n".join([
            f"level   {bar(f['level'])} {finite(f['level']):.2f}",
            f"bass    {bar(f['bass'])} {finite(f['bass']):.2f}  rise {rise(f['bass_rise'])}",
            f"mid     {bar(f['mid'])} {finite(f['mid']):.2f}  rise {rise(f['mid_rise'])}",
            f"treble  {bar(f['treble'])} {finite(f['treble']):.2f}  rise {rise(f['treble_rise'])}",
            f"flux    {bar(finite(f['total_flux']) * 5)} {finite(f['total_flux']):.3f}",
            f"onset     {'[HIT]' if onset_lit else '[   ]'}  {finite(f['seconds_since_onset']):.2f} s ago",
            f"bass hit  {'[HIT]' if bass_lit else '[   ]'}  {finite(f['seconds_since_bass_hit']):.2f} s ago",
            f"kick    {bar(f['kick_prob'])} {finite(f['kick_prob']):.2f}  {finite(f['seconds_since_kick_hit']):.2f} s ago",
            f"snare   {bar(f['snare_prob'])} {finite(f['snare_prob']):.2f}  {finite(f['seconds_since_snare_hit']):.2f} s ago",
            f"hat     {bar(f['hat_prob'])} {finite(f['hat_prob']):.2f}  {finite(f['seconds_since_hat_hit']):.2f} s ago",
        ]))

    def _update_stats(self, watts, line_amps):
        self._refresh_color()
        lay = self.layout
        n = self.led_count
        per_strip = layouts.leds_per_strip(lay)
        pitch = layouts.pitch_cm(lay)
        span_x = np.ptp(self.xy[:, 0]) + (pitch if lay["axis"] == "horizontal" else 0)
        span_y = np.ptp(self.xy[:, 1]) + (pitch if lay["axis"] == "vertical" else 0)
        counts = np.bincount(self.output_of, minlength=lay["outputs"])
        timing = layouts.data_timing(counts)
        slowest = max(timing, key=lambda row: row[1])
        rate_note = slowest[2] < ANALYZER_FPS
        full_w = n * lay["watts_per_led"]
        volts = lay["volts"]
        hist = np.array([(w, a) for _, w, a in self.history]) if self.history else np.zeros((1, 2))
        source = self.source.name if len(self.source.name) <= 40 else self.source.name[:37] + "..."
        lines = [
            f"LEDs    {n} = {lay['strip_count']} strips x {per_strip}, pitch {pitch:.1f} cm",
            f"Area    {span_x:.0f} x {span_y:.0f} cm (room {lay['room_cm'][0]:.0f} x {lay['room_cm'][1]:.0f})",
            f"Gap     {lay['spacing_cm']:.1f} cm = {lay['spacing_cm'] / pitch:.1f}x LED pitch",
            "",
            f"Data    {lay['outputs']} outputs: {' / '.join(str(c) for c in counts)} LEDs",
            f"        {slowest[1]:.1f} ms/update = {slowest[2]:.0f}/s max",
        ]
        if rate_note:
            lines.append(f"        below the {ANALYZER_FPS:.0f}/s analyzer rate!")
        lines += [
            "",
            f"Power   full white {full_w:.0f} W, {full_w / volts:.1f} A @ {volts:.0f} V",
            f"  now   {watts:.1f} W, {watts / volts:.2f} A (busiest line {line_amps.max():.2f} A)",
            f"  {HISTORY_S:.0f} s  peak {hist[:, 0].max():.1f} W, {hist[:, 0].max() / volts:.2f} A; avg {hist[:, 0].mean():.1f} W",
            f"        busiest line peak {hist[:, 1].max():.2f} A",
            "",
            f"Frames  LEDs {self.led_rate:.0f}/s{' (data limit)' if not self.led_fps_arg and self.led_fps < LED_FPS_CAP else ''}, "
            f"audio {self.audio_rate:.0f}/s, screen {self.fps:.0f}/s",
            f"Source  {source}",
            f"Strobe  {'on at %.0f BPM' % self.strobe_bpm.value() if self.strobe_check.isChecked() else 'off'}",
            f"Colour  {self.active_palette_label.text()}, {self.color_mode.currentText().lower()} mode",
        ]
        if self.ceiling is not None:
            lines.append(f"Teensy  {self.ceiling.status}, {self.ceiling.sent} commands sent")
        if self.control is not None:
            clients = self.control.clients
            lines.append(f"Control  port {self.control.port}, "
                         f"{clients} panel{'' if clients == 1 else 's'} connected"
                         + ("  [dark, waiting for a panel]" if self.waiting_for_panel else ""))
        self.stats.setText("\n".join(lines))

    def closeEvent(self, event):
        self.strip_tester.stop()
        self.frame_timer.stop()
        if self.control is not None:
            self.control.close()
        if self.ceiling is not None:
            self.ceiling.close()
        self.source.close()
        super().closeEvent(event)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--layout", default=None, help="layout JSON file (default: sim/layouts/default.json if you have saved one, else the example panel)")
    ap.add_argument("--source", default="synthetic", help="synthetic | silence | teensy | pc | path to a .npz recording")
    ap.add_argument("--effect", default=None, help="effect name to start with")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="set a parameter of the starting effect (repeatable)")
    ap.add_argument("--analyzer", action="append", default=[], metavar="NAME=VALUE",
                    help="an lc::AnalyzerTuning setting, e.g. kick_model=0 for the old bassRise kick rule")
    ap.add_argument("--led-fps", type=float, default=0.0, metavar="FPS",
                    help="LED frame rate (default: as fast as the layout's data outputs allow, "
                         f"up to {LED_FPS_CAP:.0f}); audio always runs at its own 86/s")
    ap.add_argument("--palette", default=None, help="global palette to start with, by index or name")
    ap.add_argument("--color-mode", type=int, default=None, help="0 effect defaults, 1 hold, 2 random, 3 cycle")
    ap.add_argument("--teensy", action="store_true",
                    help="drive the Teensy LED firmware as the control panel does (in place of the Potato), "
                         "and use its band stream as the audio source")
    ap.add_argument("--teensy-port", default=None, metavar="COMx",
                    help="with --teensy: the serial port (default: the first Teensy found)")
    ap.add_argument("--duration", type=float, help="close after this many seconds")
    ap.add_argument("--screenshot", help="save a PNG of the window just before closing (needs --duration)")
    ap.add_argument("--fixtures", action="store_true", help="open the room fixture map tab")
    ap.add_argument("--fixture-map", help="fixture placement JSON (default: ~/.lightceiling/fixture-map.json)")
    ap.add_argument("--control-port", type=int, default=0, metavar="PORT",
                    help="accept control-panel commands on this TCP port (see sim/control_server.py)")
    ap.add_argument("--control-wait", type=float, default=BOOT_WAIT_S, metavar="SECONDS",
                    help="with --control-port: stay dark after start until a panel answers, or this "
                         "many seconds pass (0 disables). Models how the ceiling boots")
    ap.add_argument("--control-host", default="127.0.0.1",
                    help="address to bind the control port to; 0.0.0.0 to accept the panel from "
                         "another machine on a trusted network (default: localhost)")
    args = ap.parse_args()
    args.layout = args.layout or layouts.default_path()

    app = pg.mkQApp("LightCeiling simulator")
    window = Simulator(args)
    window.show()
    if args.duration:
        def finish():
            if args.screenshot:
                window.grab().save(args.screenshot)
            print(f"simulator: LEDs {window.led_rate:.0f}/s, audio {window.audio_rate:.0f}/s, "
                  f"screen {window.fps:.0f}/s, effect '{window.effect_name}', "
                  f"build: {window.build_status.text()}")
            if window.build_errors.isVisible():
                print("compiler output:")
                print(window.build_errors.toPlainText())
            if window.engine:
                print("params: " + ", ".join(f"{p['name']}={p['value']:g}" for p in window.engine.params()))
                strobe = window.engine.strobe()
                print(f"strobe: strobe={1 if strobe['on'] else 0} strobe_bpm={strobe['bpm']:g}")
            print(window.stats.text())
            app.quit()
        QtCore.QTimer.singleShot(int(args.duration * 1000), finish)
    app.exec()


if __name__ == "__main__":
    main()

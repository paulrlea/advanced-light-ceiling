"""Room controls and fixture setup, embedded in the existing Qt panel."""
import copy
from PySide6 import QtCore, QtGui, QtWidgets
import ui as ceiling_style
from .widgets import PadTile, KnobTile, RoomHeader, PatchMap
from . import config as patch
from . import profiles
from .engine import SCENES, MOVEMENTS, validate_settings
from .runtime import Runtime


class RoomDialog(QtWidgets.QWidget):
    midi_event = QtCore.Signal(object)

    def __init__(self, model, link, path, backend, parent=None, adapter_serial=None):
        super().__init__(parent)
        self.model, self.link, self.path, self.backend = model, link, path, backend
        self.adapter_serial = adapter_serial
        self.config = patch.load(path)
        self.runtime = Runtime(self.config, backend, adapter_serial)
        self.link.on_dmx = self.runtime.feed
        self.set_sample_points()
        self.ceiling_before_blackout = None
        self.midi_enabled = False
        self.auto_movement = "Hold"
        self.midi_event.connect(self.apply_midi)
        self.setWindowTitle("Room lighting")
        self.resize(1280, 720)
        self.setObjectName("roomPage")
        self.setAutoFillBackground(True)
        self.setFont(ceiling_style.font(14))
        c = ceiling_style.C
        self.setStyleSheet(f"""
            QWidget#roomPage, QWidget#roomPage QWidget {{background:{c['BG']}; color:{c['INK']};}}
            QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
                background:{c['CELL']}; border:1px solid {c['RULE']}; padding:6px; min-height:26px;}}
            QPushButton:checked, QPushButton:focus, QComboBox:focus {{color:{c['B_GREEN']}; border-color:{c['B_GREEN']};}}
            QCheckBox {{min-height:28px;}} QCheckBox::indicator {{width:20px; height:20px;}}
            QTabBar::tab {{padding:10px;}} QTabBar::tab:selected {{color:{c['B_GREEN']};}}
        """)
        if parent is not None:
            parent.installEventFilter(self)
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        pages = ("Room", "Color", "Movement", "Scenes", "Manual Aim", "Laser", "Laser motion", "Fixture setup")
        self.header = RoomHeader(pages)
        self.header.setFixedHeight(60)
        root.addWidget(self.header)
        # Pages are chosen with B7/B8 (or by clicking the header); the combo holds the state.
        self.midi_page = QtWidgets.QComboBox()
        self.midi_page.addItems(pages)
        self.midi_page.currentTextChanged.connect(self.change_midi_page)
        self.midi_page.hide()
        self.active_scene = None
        self.aim_selection = QtWidgets.QComboBox()
        self.aim_selection.addItems(("Both scanners", "Scanner 1", "Scanner 2"))
        self.aim_selection.currentIndexChanged.connect(
            lambda i: self.runtime.aim(selection=("both", "1", "2")[i]))
        root.addWidget(self.aim_selection)
        self.aim_fine = QtWidgets.QCheckBox("Fine aiming (B4 in Manual Aim)")
        self.aim_fine.toggled.connect(lambda value: self.runtime.aim(fine=value))
        root.addWidget(self.aim_fine)
        self.aim_readout = QtWidgets.QLabel()
        self.aim_readout.setWordWrap(True)
        root.addWidget(self.aim_readout)
        self.midi_hint = QtWidgets.QLabel()
        self.midi_hint.setWordWrap(True)
        self.midi_hint.setFont(ceiling_style.font(11.5, 600))
        self.midi_hint.setStyleSheet(f"color:{c['DIM']}; border-top:2px solid {c['RULE']}; padding:6px 16px;")

        self.performance = QtWidgets.QWidget()
        performance = QtWidgets.QHBoxLayout(self.performance)
        performance.setContentsMargins(0, 0, 0, 0)
        performance.setSpacing(0)
        banks = QtWidgets.QVBoxLayout()
        banks.setSpacing(0)
        banks.setContentsMargins(13, 0, 13, 4)
        self.pad_tiles = []
        self.captions = []
        for bank in ("A", "B"):
            caption = ceiling_style.BankCaption(self.model, bank, f"BANK {bank}",
                "SCENES · BLACKOUT · BACK TO CEILING" if bank == "A" else
                (lambda: f"{self.midi_page.currentText().upper()} · B7/B8 PAGE"))
            caption.setFixedHeight(24)
            self.captions.append(caption)
            banks.addWidget(caption)
            grid = QtWidgets.QGridLayout()
            grid.setSpacing(0)
            for i in range(8):
                button = PadTile(bank, i)
                button.clicked.connect(lambda checked=False, b=bank, n=i: self.screen_pad(b,n))
                grid.addWidget(button, 1 - i // 4, i % 4)
                self.pad_tiles.append(button)
            banks.addLayout(grid, 1)
        performance.addLayout(banks, 43)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(0)
        self.knob_tiles = []
        for i in range(8):
            tile = KnobTile(i, self.screen_knob)
            grid.addWidget(tile, i//4, i%4)
            self.knob_tiles.append(tile)
        performance.addLayout(grid, 57)
        root.addWidget(self.performance, 1)
        tabs = self.tabs = QtWidgets.QTabWidget()
        scroll = self.detail_scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(tabs)
        root.addWidget(scroll, 1)
        room = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(room)
        tabs.addTab(room, "Room")
        self.controls = {}
        self.scene = QtWidgets.QComboBox()
        self.refresh_scenes()
        form.addRow("Scene", self.scene)
        recall = QtWidgets.QPushButton("Recall scene")
        recall.clicked.connect(self.recall_scene)
        form.addRow(recall)
        for key, label in (("master", "Room intensity"), ("pars", "PAR intensity"),
                           ("scanners", "Scanner intensity"), ("pulse", "Kick pulse"),
                           ("size", "Movement size")):
            widget = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
            widget.setRange(0, 100)
            widget.valueChanged.connect(lambda value, k=key: self.runtime.update({k: value/100}))
            self.controls[key] = widget
            form.addRow(label, widget)
        movement = QtWidgets.QComboBox()
        movement.addItems(MOVEMENTS)
        movement.currentTextChanged.connect(lambda value: self.runtime.update({"movement": value}))
        self.controls["movement"] = movement
        form.addRow("Movement", movement)
        period = QtWidgets.QDoubleSpinBox()
        period.setRange(2, 60)
        period.setSuffix(" seconds / cycle")
        period.valueChanged.connect(lambda value: self.runtime.update({"period": value}))
        self.controls["period"] = period
        form.addRow("Motion period", period)
        step = QtWidgets.QDoubleSpinBox()
        step.setRange(1, 25)
        step.setValue(5)
        step.setSuffix(" % / kick")
        step.setToolTip("Fraction of the selected movement width advanced on each kick; reverses at the edges.")
        step.valueChanged.connect(lambda value: self.runtime.update({"kick_step": value/100}))
        self.controls["kick_step"] = step
        form.addRow("Step per kick", step)
        def movement_fields(text):
            stepped = text == "Kick step"
            step.setVisible(stepped)
            form.labelForField(step).setVisible(stepped)
            period.setVisible(not stepped)
            form.labelForField(period).setVisible(not stepped)
        self.movement_fields = movement_fields
        movement.currentTextChanged.connect(movement_fields)
        for key, label in (("follow", "Follow ceiling color and brightness"),
                           ("chase", "Alternate PARs on detected kicks")):
            widget = QtWidgets.QCheckBox(label)
            widget.toggled.connect(lambda value, k=key: self.runtime.update({k: value}))
            self.controls[key] = widget
            form.addRow(widget)
        color = QtWidgets.QPushButton("Choose fixed color")
        color.clicked.connect(self.choose_color)
        form.addRow(color)
        buttons = QtWidgets.QHBoxLayout()
        for label, action in (("Room blackout", self.blackout), ("Restore room", self.restore)):
            button = QtWidgets.QPushButton(label)
            button.clicked.connect(action)
            buttons.addWidget(button)
        form.addRow(buttons)
        save = QtWidgets.QPushButton("Save room + ceiling as scene")
        save.clicked.connect(self.save_scene)
        form.addRow(save)
        self.midi_toggle = QtWidgets.QCheckBox("Use MIDI knobs/pads for Room while this screen is open")
        self.midi_toggle.toggled.connect(self.set_midi)
        form.addRow(self.midi_toggle)
        self.update_midi_hint()
        self.preview = QtWidgets.QLabel()
        self.preview.setWordWrap(True)
        form.addRow("Output preview", self.preview)
        note = QtWidgets.QLabel("Kick step advances on detected kicks; Sweep/Circle use seconds. Scanners use open beam/gobo; "
                                "lamp, reset and hardware strobe commands are excluded.")
        note.setWordWrap(True)
        form.addRow(note)
        laser = QtWidgets.QWidget()
        laser_form = QtWidgets.QFormLayout(laser)
        tabs.addTab(laser, "Laser")
        hint = QtWidgets.QLabel("Stored patterns for wall projection. Color values are editable placeholders. "
            "Enable the fixture in Setup. Saved scenes include these controls.")
        hint.setWordWrap(True)
        laser_form.addRow(hint)
        for key, label, high in (("laser_group", "Pattern group", 255),
                ("laser_pattern", "Pattern number", 255), ("laser_size", "Pattern size", 255),
                ("laser_rotation", "Rotation angle", 127), ("laser_x", "Horizontal position", 127),
                ("laser_y", "Vertical position", 127), ("laser_effect", "Built-in effect (0 = off)", 255),
                ("laser_speed", "Effect speed", 255), ("laser_color", "Fixed color value", 69)):
            widget = QtWidgets.QSpinBox()
            widget.setRange(0, high)
            widget.valueChanged.connect(lambda value, k=key: self.runtime.update({k: value}))
            self.controls[key] = widget
            laser_form.addRow(label, widget)
        widget = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        widget.setRange(0,100)
        widget.valueChanged.connect(lambda value: self.runtime.update({"laser": value/100}))
        self.controls["laser"] = widget
        laser_form.addRow("Laser intensity", widget)
        widget = QtWidgets.QCheckBox("Match room color to nearest laser color")
        widget.toggled.connect(lambda value: self.runtime.update({"laser_follow": value}))
        self.controls["laser_follow"] = widget
        laser_form.addRow(widget)
        setup = QtWidgets.QWidget()
        setup_layout = QtWidgets.QVBoxLayout(setup)
        tabs.addTab(setup, "Fixture setup")
        instructions = QtWidgets.QLabel("Edit each fixture, then Apply setup. Output starts when the adapter connects. "
            "PAR values start at 0 as editable placeholders, not confirmed defaults. "
            "Every fixture is sent on all 512 channels at all times; set any start address 1-512. "
            "Overlapping addresses are reported by name when you apply.")
        instructions.setWordWrap(True)
        setup_layout.addWidget(instructions)
        self.fixture = QtWidgets.QComboBox()
        self.fixture.addItems([f["name"] for f in self.config["fixtures"]])
        setup_layout.addWidget(self.fixture)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        setup_layout.addWidget(scroll)
        self.editor = QtWidgets.QWidget()
        self.editor_form = QtWidgets.QFormLayout(self.editor)
        scroll.setWidget(self.editor)
        self.fields = {}
        self.edit_index = None
        self.fixture.currentIndexChanged.connect(self.select_fixture)
        self.select_fixture(0)
        self.patch_map = PatchMap()
        setup_layout.addWidget(self.patch_map)
        adding = QtWidgets.QHBoxLayout()
        self.new_kind = QtWidgets.QComboBox()
        for kind in profiles.KINDS:
            self.new_kind.addItem(profiles.label(kind), kind)
        adding.addWidget(self.new_kind, 1)
        add_fixture = QtWidgets.QPushButton("Add fixture")
        add_fixture.clicked.connect(lambda: self.add_fixture(self.new_kind.currentData()))
        adding.addWidget(add_fixture)
        remove_fixture = QtWidgets.QPushButton("Remove selected")
        remove_fixture.clicked.connect(self.remove_fixture)
        adding.addWidget(remove_fixture)
        setup_layout.addLayout(adding)
        add_laser = QtWidgets.QPushButton("Add KeoBin laser (16 channels)")
        add_laser.clicked.connect(self.add_laser)
        add_laser.hide()
        apply_button = QtWidgets.QPushButton("Apply setup and save")
        apply_button.clicked.connect(self.apply_setup)
        setup_layout.addWidget(apply_button)
        import_map = QtWidgets.QPushButton("Import PAR sampling positions from fixture map…")
        import_map.clicked.connect(self.import_sample_points)
        setup_layout.addWidget(import_map)
        close = QtWidgets.QPushButton("Back to ceiling")
        close.clicked.connect(self.hide)
        root.addWidget(self.midi_hint)
        close.hide()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(100)
        self.setup_readout = QtWidgets.QLabel("K1 fixture · K2 field · K3 value · K4 text cursor · K5 text length")
        setup_layout.addWidget(self.setup_readout)
        self.setup_field = 0
        self.change_midi_page("Room")

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), ceiling_style.COLOR["BG"])

    def eventFilter(self, watched, event):
        if watched is self.parentWidget() and event.type() == QtCore.QEvent.Type.Resize:
            self.fit_parent()
        return super().eventFilter(watched, event)

    def fit_parent(self):
        parent = self.parentWidget()
        if parent is not None:
            scale = min(parent.height()/720, parent.width()/1280)
            top = int(34 * scale)
            bottom = getattr(parent, "mode_bar_height", 0)   # keep the mode bar showing
            self.setGeometry(0, top, parent.width(), parent.height()-top-bottom)

    visibility = None          # main.py: repaint the ceiling's status strip and mode bar

    def showEvent(self, event):
        self.fit_parent()
        self.raise_()
        super().showEvent(event)
        if self.visibility:
            self.visibility()

    def keyPressEvent(self, event):
        # Do not let unhandled DMX keystrokes alter the hidden ceiling page.
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.hide()
        event.accept()

    def keyReleaseEvent(self, event):
        event.accept()

    def add_laser(self):
        self.store_fields()
        try:
            try:
                address = patch.next_free_address(self.config, "laser", start=201)
            except ValueError:
                address = patch.next_free_address(self.config, "laser")
        except ValueError:
            self.error("No free block of 16 channels")
            return
        names = {f["name"] for f in self.config["fixtures"]}
        n = 1
        while f"Wall laser {n}" in names:
            n += 1
        f = patch.laser_fixture(address, f"Wall laser {n}")
        self.config["fixtures"].append(f)
        self.fixture.addItem(f["name"])
        self.fixture.setCurrentIndex(len(self.config["fixtures"])-1)

    def add_fixture(self, kind=None):
        """Add a fixture at the first free address. Kind defaults to the selected fixture's."""
        self.store_fields()
        if kind is None:
            current = self.config["fixtures"][self.fixture.currentIndex()] if self.config["fixtures"] else None
            kind = current["kind"] if current else "par"
        try:
            address = patch.next_free_address(self.config, kind)
        except ValueError as exc:
            self.error(exc)
            return
        names = {f["name"] for f in self.config["fixtures"]}
        short = profiles.label(kind).split(",")[0]
        n = 1
        while f"{short} {n}" in names:
            n += 1
        f = patch.new_fixture(kind, f"{short} {n}", address)
        self.config["fixtures"].append(f)
        self.fixture.addItem(f["name"])
        self.fixture.setCurrentIndex(len(self.config["fixtures"]) - 1)
        self.header.say(f"Added {f['name']} at DMX {address}. Apply setup (B2) to send it.", "warn")

    def remove_fixture(self):
        index = self.fixture.currentIndex()
        if len(self.config["fixtures"]) <= 1 or index < 0:
            self.error("Keep at least one fixture in the patch")
            return
        self.edit_index = None
        name = self.config["fixtures"].pop(index)["name"]
        self.fixture.blockSignals(True)
        self.fixture.removeItem(index)
        self.fixture.blockSignals(False)
        self.select_fixture(max(0, min(index, self.fixture.count() - 1)))
        self.header.say(f"Removed {name}. Apply setup (B2) to save.", "warn")

    def refresh_patch(self):
        if hasattr(self, "patch_map") and self.midi_page.currentText() == "Fixture setup":
            self.store_fields()
            self.patch_map.set_patch(self.patch_colours(), self.fixture.currentIndex())

    def patch_colours(self):
        palette = ("#FF563C", "#78DC8C", "#FFB042", "#5AB4FF", "#D27BFF", "#3CE0D2", "#F4E04D", "#FF7FB0")
        return [(f["name"], f["address"], profiles.channels(f["kind"]), palette[i % len(palette)])
                for i, f in enumerate(self.config["fixtures"])]

    def set_sample_points(self):
        points = [(f["sample_x"], f["sample_y"]) for f in self.config["fixtures"]
                  if profiles.is_color(f["kind"])][:12]
        self.link.dmx_points = points or [(183.0, 183.0)]

    def import_sample_points(self):
        import json
        name, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import fixture map", "", "JSON (*.json)")
        if not name:
            return
        try:
            from pathlib import Path
            data = json.loads(Path(name).read_text(encoding="utf-8"))
            if data.get("version") != 1:
                raise ValueError("Unsupported fixture map version")
            self.store_fields()
            config = copy.deepcopy(self.config)
            for f in config["fixtures"]:
                if profiles.is_color(f["kind"]):
                    pose = data["placements"].get(f"{f['kind']}:{f['address']}") or data["placements"][f"par:{f['address']}"]
                    f["sample_x"] = float(patch.number(pose["x"], 0, 100000, "Sample X"))
                    f["sample_y"] = float(patch.number(pose["y"], 0, 100000, "Sample Y"))
            self.config = config
            self.edit_index = None
            self.edit_index = None
            self.select_fixture(self.fixture.currentIndex())
            self.header.say("Positions imported. Apply setup to save and send them.", "warn")
        except (ValueError, KeyError, TypeError, OSError) as exc:
            self.error(f"Could not import PAR positions: {exc}")

    def set_midi(self, enabled):
        # Do not synthesize pad releases: those can save/recall existing presets.
        if enabled and (self.model.pads_down or any(self.model.joy.values())):
            self.midi_toggle.blockSignals(True)
            self.midi_toggle.setChecked(False)
            self.midi_toggle.blockSignals(False)
            self.error("Release ceiling pads and joystick before switching MIDI controls")
            return
        self.midi_enabled = enabled
        self.runtime.aim(pan=0)
        self.update_midi_hint()
        if enabled:
            self.show()
        elif self.parentWidget() is not None:
            self.hide()

    def screen_pad(self, bank, index):
        from midi_in import Pad
        # Screen buttons work even when the controller is assigned to the ceiling.
        before = self.midi_enabled
        self.midi_enabled = True
        self.apply_midi(Pad(bank, index, True))
        if not (bank == "A" and index == 7):
            self.midi_enabled = before
        self.update_midi_hint()

    def screen_knob(self, index, delta):
        from midi_in import Knob
        before = self.midi_enabled
        self.midi_enabled = True
        self.apply_midi(Knob(index, delta))
        self.midi_enabled = before
        self.update_midi_hint()

    def knob_keys(self):
        rate = "kick_step" if self.runtime.snapshot()["settings"]["movement"] == "Kick step" else "period"
        return {
            "Room": ("master","pars","scanners","pulse","size",rate,"red","blue"),
            "Color": ("master","red","green","blue","pulse"),
            "Movement": ("master","scanners","size","period","kick_step"),
            "Scenes": ("master", "scene_select"), "Manual Aim": ("master","scanners","pan_nudge","tilt_nudge"),
            "Laser": ("laser","laser_group","laser_pattern","laser_size","laser_color","laser_effect","laser_speed"),
            "Laser motion": ("laser","laser_x","laser_y","laser_rotation","size","kick_step"),
            "Fixture setup": ()}[self.midi_page.currentText()]

    def change_midi_page(self, page):
        self.runtime.aim(pan=0)
        if page == "Manual Aim":
            movement = self.runtime.snapshot()["settings"]["movement"]
            if movement != "Manual":
                self.auto_movement = movement
            self.runtime.update({"movement": "Manual"})
        if hasattr(self, "controls"):
            self.sync_controls()
        if hasattr(self, "detail_scroll"):
            setup = page == "Fixture setup"
            self.detail_scroll.setVisible(setup)
            self.performance.setVisible(not setup)
            if setup:
                self.tabs.setCurrentIndex(2)
                self.refresh_patch()
        self.update_midi_hint()

    def update_midi_hint(self):
        page = self.midi_page.currentText()
        if hasattr(self, "header") and hasattr(self, "runtime"):
            self.header.set_state(page, self.header.items)
        labels = {
            "Room": "K1–K6: room / PAR / scanner / pulse / movement size / period or kick step; K7/K8: red / blue.",
            "Color": "K1: master; K2–K4: red / green / blue (selects fixed color); K5: pulse; B1: follow ceiling; B2: kick chase.",
            "Movement": "K1: master; K2: scanner intensity; K3: size; K4: period; K5: kick step; B1–B4: Hold / Sweep / Circle / Kick step; B5: Manual Aim.",
            "Scenes": "K1: master; K2: select scene; B1: recall; B5: save controller slot; B6: next save slot.",
            "Manual Aim": "Left wheel: pan speed (release holds). Right wheel: down to up across the tilt range. B1/B2/B3: scanner 1 / 2 / both; B4: fine; B5: resume automatic movement. K1: master; K2: scanner intensity; K3: pan nudge; K4: tilt nudge."
        }
        labels.update({"Laser": "K1–K7: intensity / group / pattern / size / color / effect / speed; B1: match ceiling.",
            "Laser motion": "K1–K6: intensity / horizontal / vertical / rotation / movement size / kick step.",
            "Fixture setup": "K1: fixture · K2: field · K3: value (address: any 1-512) · K4/K5: text cursor / length · B1 toggle · B2 apply and save · B3 add another of this type · B4 remove."})
        mode = "DMX" if self.midi_enabled else "Ceiling"
        extra = ""
        extra += f" Selected: {self.scene.currentText()} · Save slot {getattr(self, 'controller_slot', 1)}" if page == "Scenes" else ""
        self.midi_hint.setText(f"MIDI: {mode.upper()} · B7/B8 pages · B7+B8 Ceiling/DMX\n{labels[page]}{extra}")
        if hasattr(self, "pad_tiles"):
            self.refresh_tiles(page)
        self.aim_selection.setVisible(page == "Manual Aim")
        self.aim_fine.setVisible(page == "Manual Aim")
        self.aim_readout.setVisible(page == "Manual Aim")

    KNOB_INFO = {  # label, description, (low, high), unit; 0-1 values show as percent
        "master": ("Room level", "Everything on the DMX cable", (0, 1), "%"),
        "pars": ("Colour fixtures", "Level of PARs and other colour fixtures", (0, 1), "%"),
        "scanners": ("Scanners", "Scanner beam level", (0, 1), "%"),
        "pulse": ("Kick pulse", "How hard each kick pumps the room", (0, 1), "%"),
        "size": ("Move size", "How far scanners travel", (0, 1), "%"),
        "period": ("Move period", "Seconds per movement cycle", (2, 60), "S"),
        "kick_step": ("Kick step", "Movement per detected kick", (0.01, 0.25), "%"),
        "red": ("Red", "Fixed colour; turning it stops following the ceiling", (0, 1), "%"),
        "green": ("Green", "Fixed colour; turning it stops following the ceiling", (0, 1), "%"),
        "blue": ("Blue", "Fixed colour; turning it stops following the ceiling", (0, 1), "%"),
        "scene_select": ("Scene", "Pick, then B1 recalls it", None, ""),
        "pan_nudge": ("Pan nudge", "Fine pan for the selected scanner", None, ""),
        "tilt_nudge": ("Tilt nudge", "Fine tilt for the selected scanner", None, ""),
        "laser": ("Laser level", "Laser output level", (0, 1), "%"),
        "laser_group": ("Pattern group", "Stored pattern bank", (0, 255), ""),
        "laser_pattern": ("Pattern", "Pattern number in the group", (0, 255), ""),
        "laser_size": ("Size", "Pattern size", (0, 255), ""),
        "laser_color": ("Colour", "Fixed laser colour value", (0, 69), ""),
        "laser_effect": ("Effect", "Built-in effect, 0 = off", (0, 255), ""),
        "laser_speed": ("Speed", "Built-in effect speed", (0, 255), ""),
        "laser_x": ("Horizontal", "Pattern position", (0, 127), ""),
        "laser_y": ("Vertical", "Pattern position", (0, 127), ""),
        "laser_rotation": ("Rotation", "Pattern angle", (0, 127), ""),
    }

    def refresh_tiles(self, page):
        settings = self.runtime.snapshot()["settings"]
        blackout = settings["blackout"]
        for i, name in enumerate(SCENES):
            if i < 4:
                self.pad_tiles[i].show_pad(name, "LIVE" if self.active_scene == name and not blackout else None,
                                           "on" if self.active_scene == name and not blackout else "idle")
        self.pad_tiles[4].show_pad("Blackout", "ON" if blackout else "TAP", "selected" if blackout else "reserved")
        self.pad_tiles[5].show_pad("Restore", "LIGHTS BACK" if blackout else None, "idle")
        self.pad_tiles[6].show_pad("")
        self.pad_tiles[7].show_pad("Ceiling", "BACK", "idle")

        def toggle(label, on):
            return (label, "ON" if on else "OFF", "on" if on else "idle")
        movement = settings["movement"]
        selection = self.aim_selection.currentIndex()
        b = {"Room": [], "Color": [toggle("Follow ceiling", settings["follow"]), toggle("Kick chase", settings["chase"])],
             "Movement": [toggle(m, movement == m) for m in MOVEMENTS[:4]] + [("Manual aim", None, "idle")],
             "Manual Aim": [toggle("Scanner 1", selection == 1), toggle("Scanner 2", selection == 2),
                            toggle("Both", selection == 0), toggle("Fine", self.aim_fine.isChecked()),
                            ("Resume", movement if movement != "Manual" else self.auto_movement, "idle")],
             "Laser": [toggle("Match ceiling", settings["laser_follow"])], "Laser motion": [],
             "Scenes": [("Recall", self.scene.currentText().upper(), "idle"), None, None, None,
                        ("Save slot", f"SLOT {getattr(self, 'controller_slot', 1)}", "idle"), ("Next slot", None, "idle")],
             "Fixture setup": [("Toggle field", None, "idle"), ("Apply + save", None, "idle"),
                               ("Add fixture", None, "idle"), ("Remove", None, "idle")]}[page]
        b = (b + [None] * 6)[:6]
        pages = [self.midi_page.itemText(i) for i in range(self.midi_page.count())]
        here = pages.index(page)
        b += [("Prev page", pages[here - 1].upper(), "idle"), ("Next page", pages[(here + 1) % len(pages)].upper(), "idle")]
        for i, item in enumerate(b):
            self.pad_tiles[8 + i].show_pad(*(item or ("",)))

        keys = self.knob_keys()
        for i, tile in enumerate(self.knob_tiles):
            key = keys[i] if i < len(keys) else ""
            if not key:
                tile.show_knob(None)
                continue
            label, desc, span, unit = self.KNOB_INFO.get(key, (key.replace("_", " ").title(), "", (0, 1), ""))
            value = settings.get(key)
            if key in ("red", "green", "blue"):
                value = settings["color"][("red", "green", "blue").index(key)]
            if key == "scene_select":
                tile.show_knob(label, 0, self.scene.currentText(), "", desc)
            elif key.endswith("_nudge"):
                tile.show_knob(label, 0, "±", "TURN", desc)
            elif isinstance(value, (int, float)):
                low, high = span
                fraction = max(0.0, min(1.0, (value - low) / (high - low)))
                if unit == "%":
                    number = f"{value * 100:.0f}"
                elif high > 1 and float(value).is_integer():
                    number = f"{int(value)}"
                else:
                    number = f"{value:.1f}"
                tile.show_knob(label, fraction, number, unit, desc)
            else:
                tile.show_knob(label, 0, str(value), "", desc)
        for caption in getattr(self, "captions", ()):
            caption.update()

    def resume_movement(self):
        self.runtime.aim(pan=0)
        self.runtime.update({"movement": self.auto_movement})
        self.midi_page.setCurrentText("Movement")
        self.sync_controls()

    def hideEvent(self, event):
        self.runtime.aim(pan=0)
        self.midi_toggle.setChecked(False)
        super().hideEvent(event)
        if self.visibility:
            self.visibility()

    @QtCore.Slot(object)
    def apply_midi(self, event):
        from midi_in import Knob, Pad, Key, Wheel, Disconnected
        if isinstance(event, Disconnected):
            self.runtime.aim(pan=0)
            return
        if not self.midi_enabled:
            return
        page = self.midi_page.currentText()
        if isinstance(event, Wheel):
            if page == "Manual Aim" and self.runtime.snapshot()["settings"]["movement"] == "Manual":
                if event.axis == "pitch":
                    speed = 0 if abs(event.value) <= 0.0625 else event.value
                    self.runtime.aim(pan=speed)
                elif event.axis == "modulation":
                    # Scanner coordinates increase toward the floor.
                    self.runtime.aim(tilt=1 - event.value)
            return
        if isinstance(event, Knob):
            settings = self.runtime.snapshot()["settings"]
            rate = "kick_step" if settings["movement"] == "Kick step" else "period"
            if page == "Fixture setup":
                fields = list(self.fields.values())
                if event.index == 0:
                    self.fixture.setCurrentIndex((self.fixture.currentIndex()+event.delta)%self.fixture.count())
                elif fields:
                    if event.index == 1:
                        self.setup_field = (self.setup_field+event.delta)%len(fields)
                    widget = fields[self.setup_field%len(fields)]
                    widget.setFocus()
                    if event.index == 2:
                        if isinstance(widget,QtWidgets.QCheckBox): widget.toggle()
                        elif isinstance(widget,QtWidgets.QLineEdit):
                            text = widget.text() or " "
                            pos = min(widget.cursorPosition(),len(text)-1)
                            alphabet = " ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
                            char = text[pos]
                            at = alphabet.find(char)
                            text = text[:pos]+alphabet[(max(0,at)+event.delta)%len(alphabet)]+text[pos+1:]
                            widget.setText(text)
                            widget.setCursorPosition(pos)
                        else: widget.stepBy(event.delta)
                    if isinstance(widget,QtWidgets.QLineEdit):
                        if event.index == 3:
                            widget.setCursorPosition(max(0,min(len(widget.text()),widget.cursorPosition()+event.delta)))
                        elif event.index == 4:
                            if event.delta>0: widget.setText(widget.text()+" ")
                            else: widget.setText(widget.text()[:-1])
                    self.setup_readout.setText("Editing: "+list(self.fields)[self.setup_field%len(fields)].replace("_"," "))
                return
            keys = self.knob_keys()
            if event.index < len(keys):
                key = keys[event.index]
                if key == "scene_select":
                    self.scene.setCurrentIndex((self.scene.currentIndex()+event.delta)%self.scene.count())
                    self.update_midi_hint()
                    return
                if key.endswith("_nudge"):
                    self.runtime.nudge(key.split("_")[0], event.delta)
                    return
                if key in ("red", "green", "blue"):
                    color = list(settings["color"])
                    i = ("red", "green", "blue").index(key)
                    color[i] = max(0, min(1, color[i]+event.delta*0.01))
                    self.runtime.update({"color": color, "follow": False})
                    self.sync_controls()
                    return
                value = self.runtime.snapshot()["settings"][key]
                if key.startswith("laser_"):
                    widget = self.controls[key]
                    widget.setValue(widget.value()+event.delta)
                    self.sync_controls()
                    return
                low, high, step = ((2, 60, 0.1) if key == "period" else
                                   (0.01, 0.25, 0.01) if key == "kick_step" else (0, 1, 0.01))
                self.runtime.update({key: max(low, min(high, value + event.delta * step))})
                self.sync_controls()
        elif isinstance(event, Pad) and event.bank == "A" and event.pressed:
            if event.index < 4:
                self.scene.setCurrentText(list(SCENES)[event.index])
                self.recall_scene()
            elif event.index == 4:
                self.blackout()
            elif event.index == 5:
                self.restore()
            elif event.index == 7:
                self.midi_toggle.setChecked(False)
        elif isinstance(event, Pad) and event.bank == "B" and event.pressed:
            if event.index in (6, 7):
                self.midi_page.setCurrentIndex((self.midi_page.currentIndex() + (-1 if event.index == 6 else 1)) % self.midi_page.count())
            elif page == "Fixture setup":
                if event.index == 0:
                    fields = list(self.fields.values())
                    if fields:
                        widget = fields[self.setup_field%len(fields)]
                        if isinstance(widget,QtWidgets.QCheckBox): widget.toggle()
                elif event.index == 1: self.apply_setup()
                elif event.index == 2: self.add_fixture()
                elif event.index == 3: self.remove_fixture()
            elif page == "Laser" and event.index == 0:
                self.runtime.update({"laser_follow": not self.runtime.snapshot()["settings"]["laser_follow"]})
                self.sync_controls()
            elif page == "Color" and event.index in (0, 1):
                key = "follow" if event.index == 0 else "chase"
                self.runtime.update({key: not self.runtime.snapshot()["settings"][key]})
                self.sync_controls()
            elif page == "Movement":
                if event.index < 4:
                    self.runtime.update({"movement": MOVEMENTS[event.index]})
                    self.sync_controls()
                elif event.index == 4:
                    self.midi_page.setCurrentText("Manual Aim")
            elif page == "Manual Aim":
                if event.index < 3:
                    self.aim_selection.setCurrentIndex((1, 2, 0)[event.index])
                elif event.index == 3:
                    self.aim_fine.toggle()
                elif event.index == 4:
                    self.resume_movement()
            elif page == "Scenes":
                if event.index == 5:
                    self.controller_slot = getattr(self,"controller_slot",1)%4+1
                    return
                if event.index == 4:
                    name = f"Controller slot {getattr(self,'controller_slot',1)}"
                    settings = self.runtime.snapshot()["settings"]
                    settings["blackout"] = False
                    self.config.setdefault("scenes",{})[name] = dict(room=settings, ceiling=self.ceiling_snapshot())
                    try:
                        patch.save(self.path,self.config)
                        self.refresh_scenes()
                    except (ValueError,OSError) as exc: self.error(exc)
                    return
                if event.index == 0:
                    self.recall_scene()
        elif isinstance(event, Key):
            self.model.apply(event)

    def error(self, exc):
        # Never a modal box: on the kiosk there is no mouse to close it, and a show can't stop.
        self.header.say(str(exc), "bad")

    def blackout(self):
        self.runtime.aim(pan=0)
        self.runtime.update({"blackout": True})
        setting = self.model.setting("brightness", "global")
        if setting is not None and self.ceiling_before_blackout is None:
            self.ceiling_before_blackout = setting.value
            setting.value = 0
            self.model._send(setting)
            self.model._emit("knobs")

    def restore(self):
        if self.ceiling_before_blackout is not None:
            setting = self.model.setting("brightness", "global")
            setting.value = self.ceiling_before_blackout
            self.ceiling_before_blackout = None
            self.model._send(setting)
            self.model._emit("knobs")
        self.runtime.update({"blackout": False})
        self.update_midi_hint()

    def choose_color(self):
        color = QtWidgets.QColorDialog.getColor(parent=self)
        if color.isValid():
            self.runtime.update({"color": [color.redF(), color.greenF(), color.blueF()], "follow": False})
            self.sync_controls()

    def refresh_scenes(self):
        self.scene.clear()
        self.scene.addItems(list(SCENES) + sorted(self.config.get("scenes", {})))
        if hasattr(self, "midi_hint"):
            self.update_midi_hint()

    def ceiling_snapshot(self):
        result = dict(effect=self.model.effect_index,
                    params={s.name: s.value for s in self.model.effect.settings},
                    globals={s.name: s.value for s in self.model.globals if s.name != "strobe"})
        if self.ceiling_before_blackout is not None:
            result["globals"]["brightness"] = self.ceiling_before_blackout
        return result

    def save_scene(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "Save scene", "Scene name")
        name = name.strip()
        if not ok or not name:
            return
        if name in SCENES:
            self.error("Choose a name other than a built-in scene name")
            return
        settings = self.runtime.snapshot()["settings"]
        settings["blackout"] = False
        self.config.setdefault("scenes", {})[name] = dict(room=settings, ceiling=self.ceiling_snapshot())
        try:
            patch.save(self.path, self.config)
            self.refresh_scenes()
            self.scene.setCurrentText(name)
        except (ValueError, OSError) as exc:
            self.error(exc)

    def recall_scene(self):
        name = self.scene.currentText()
        self.active_scene = name
        try:
            if name in SCENES:
                self.runtime.update(SCENES[name])
            else:
                scene = self.config["scenes"][name]
                room = validate_settings(scene["room"])
                ceiling = scene["ceiling"]
                index = patch.integer(ceiling["effect"], 0, len(self.model.effects)-1, "Effect")
                for values in (ceiling["params"], ceiling["globals"]):
                    for value in values.values():
                        patch.number(value, -1e9, 1e9, "Scene value")
                self.model.select_effect(index)
                for group, values in (("effect", ceiling["params"]), ("global", ceiling["globals"])):
                    for key, value in values.items():
                        if key == "strobe":
                            continue
                        setting = self.model.setting(key, group)
                        if setting is not None:
                            setting.value = setting.clamped(value)
                            if key == "brightness" and self.ceiling_before_blackout is not None:
                                self.ceiling_before_blackout = setting.value
                                setting.value = 0
                            self.model._send(setting)
                room["blackout"] = self.runtime.snapshot()["settings"]["blackout"]
                self.runtime.update(room)
                self.model._emit("knobs")
            self.sync_controls()
        except (ValueError, KeyError, TypeError) as exc:
            self.error(exc)

    def sync_controls(self):
        values = self.runtime.snapshot()["settings"]
        for key, widget in self.controls.items():
            widget.blockSignals(True)
            if isinstance(widget, QtWidgets.QSlider):
                widget.setValue(round(values[key] * 100))
            elif isinstance(widget, QtWidgets.QCheckBox):
                widget.setChecked(values[key])
            elif isinstance(widget, QtWidgets.QComboBox):
                widget.setCurrentText(values[key])
            else:
                widget.setValue(values[key]*100 if key == "kick_step" else values[key])
            widget.blockSignals(False)
        self.movement_fields(values["movement"])

    def store_fields(self):
        if self.edit_index is None:
            return
        f = self.config["fixtures"][self.edit_index]
        for key, widget in self.fields.items():
            if isinstance(widget, QtWidgets.QCheckBox):
                f[key] = widget.isChecked()
            elif isinstance(widget, QtWidgets.QLineEdit):
                f[key] = widget.text().strip()
            else:
                f[key] = widget.value()

    def select_fixture(self, index):
        self.store_fields()
        while self.editor_form.rowCount():
            self.editor_form.removeRow(0)
        self.fields = {}
        self.edit_index = index
        f = self.config["fixtures"][index]
        for key, value in f.items():
            if key == "kind":
                self.editor_form.addRow("Profile", QtWidgets.QLabel(
                    profiles.label(value)))
                continue
            if key == "verified":
                continue
            if type(value) is bool:
                widget = QtWidgets.QCheckBox()
                widget.setChecked(value)
            elif isinstance(value, str):
                widget = QtWidgets.QLineEdit(value)
            elif key in ("sample_x", "sample_y"):
                widget = QtWidgets.QDoubleSpinBox()
                widget.setRange(0, 100000)
                widget.setDecimals(1)
                widget.setSuffix(" cm")
                widget.setValue(value)
                widget.setToolTip("Teensy ceiling sampling position in room coordinates. "
                                  "Simulator preview uses the PAR's fixture-map position instead.")
            elif isinstance(value, int):
                widget = QtWidgets.QSpinBox()
                widget.setRange(1 if key == "address" else 0, 512 if key == "address" else 255)
                widget.setValue(value)
            else:
                widget = QtWidgets.QDoubleSpinBox()
                widget.setRange(0, 1)
                widget.setDecimals(3)
                widget.setSingleStep(0.01)
                widget.setValue(value)
            self.fields[key] = widget
            labels = {"manual": "Ch 6 manual RGB value",
                      "strobe_off": "Ch 5 strobe-off value", "speed_off": "Ch 7 inactive speed",
                      "control": "Neutral control (0–10 only)"}
            self.editor_form.addRow(labels.get(key, key.replace("_", " ").capitalize()), widget)

    def apply_setup(self):
        try:
            self.store_fields()
            config = patch.validate(self.config)
            # Verify before stopping the current output; persist before activating anything.
            patch.save(self.path, config)
            settings = self.runtime.snapshot()["settings"]
            self.runtime.close()
            self.config = config
            self.runtime = Runtime(config, self.backend, self.adapter_serial, settings=settings)
            self.edit_index = None
            self.select_fixture(self.fixture.currentIndex())
            self.link.on_dmx = self.runtime.feed
            self.set_sample_points()
            self.sync_controls()
        except (ValueError, OSError) as exc:
            self.error(exc)

    def tick(self):
        self.runtime.beat()
        state = self.runtime.snapshot()
        aims = []
        for i, f in enumerate(self.runtime.engine.config["fixtures"]):
            if f["kind"] == "scanner" and i in state["positions"]:
                values = state["positions"][i]
                aims.append(f"{f['name']}: pan {values[0]*100:.1f}% / tilt {values[1]*100:.1f}%")
        self.aim_readout.setText("Commanded position · " + " · ".join(aims))
        send_preview = getattr(self.link, "send_fixture_preview", None)
        if send_preview is not None and self.backend == "preview":
            send_preview(state["frame"], self.runtime.engine.config)
        self.header.set_state(self.midi_page.currentText(), self.health(state))
        if state["error"] and state["error"] != getattr(self, "_shown_error", ""):
            self.header.say(state["error"], "bad")
        self._shown_error = state["error"]
        self.refresh_patch()
        lines = []
        for f in self.runtime.engine.config["fixtures"]:
            start = f["address"] - 1
            count = profiles.channels(f["kind"])
            lines.append(f"{f['name']} @{start+1}: " + " ".join(str(v) for v in state["frame"][start:start+count]))
        self.preview.setText("\n".join(lines))
        self.update_midi_hint()

    def health(self, state=None):
        """[(text, ok|warn|bad|dim)] for the room header and the ceiling page's live block."""
        state = state or self.runtime.snapshot()
        connected = self.backend == "preview" or state["enabled"]
        fixtures = self.runtime.engine.config["fixtures"]
        live = sum(1 for f in fixtures if f["enabled"])
        return [(f"{self.backend} · {state['status']}", "ok" if connected else "bad"),
                (f"{live}/{len(fixtures)} fixtures", "ok" if live else "warn"),
                ("blackout" if state["settings"]["blackout"] else (self.active_scene or "manual"),
                 "bad" if state["settings"]["blackout"] else "ok"),
                ("following ceiling" if state["fresh"] and state["settings"]["follow"] else
                 "ceiling cues" if state["fresh"] else "no ceiling cues",
                 "ok" if state["fresh"] else "warn")]

    def summary(self):
        """What the ceiling page's live block shows about the room."""
        state = self.runtime.snapshot()
        settings = state["settings"]
        return dict(health=self.health(state), master=settings["master"],
                    blackout=settings["blackout"], movement=settings["movement"],
                    scene=self.active_scene, color=tuple(settings["color"]),
                    follow=settings["follow"])

    def shutdown(self):
        self.timer.stop()
        self.link.on_dmx = None
        self.runtime.close()

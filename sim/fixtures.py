"""Top-down fixture layout and DMX preview. Never opens lighting hardware."""
import collections
import copy
import json
import math
import pathlib
import sys
import time

import numpy as np
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "Control"))
from dmx.config import default_config, new_fixture, number
from dmx.engine import Engine, LOOKS, LOOK_NAMES
from dmx import profiles


def fixture_key(fixture):
    return f"{fixture['profile']}:{fixture['address']}"


def moves(fixture):
    jobs = profiles.get(fixture["profile"])["channels"]
    return "pan" in jobs or "tilt" in jobs


def placement(index, fixture, width, depth):
    if fixture["group"] == "fx":
        return dict(x=width/2, y=depth*0.15, height=240.0, yaw=0.0,
                    pitch=0.0, beam=20.0, pan_span=60.0, tilt_span=40.0)
    scanner = moves(fixture)
    points = [(0.12, 0.12), (0.88, 0.12), (0.12, 0.88), (0.88, 0.88),
              (0.3, 0.08), (0.7, 0.08)]
    x, y = points[index % len(points)]
    return dict(x=x*width, y=y*depth, height=240.0, yaw=0.0 if y < 0.5 else 180.0,
                pitch=45.0, beam=12.0 if scanner else 45.0,
                pan_span=180.0, tilt_span=90.0)


def validate_map(data):
    if data.get("version") != 1 or not isinstance(data.get("placements"), dict):
        raise ValueError("Unsupported fixture map")
    bounds = dict(x=(0, 100000), y=(0, 100000), height=(1, 10000), yaw=(-360, 360),
                  pitch=(-89, 89), beam=(1, 100), pan_span=(0, 360), tilt_span=(0, 180))
    for item in data["placements"].values():
        for key, (low, high) in bounds.items():
            number(item[key], low, high, key)
    return copy.deepcopy(data)


def hit_point(pose, pan, tilt, room, scanner=True):
    """Intersect an illustrative beam ray with room floor/walls/ceiling, in cm.

    yaw 0 faces +y; positive pitch points down. Pan/tilt spans are calibration
    inputs, not claimed Roboscan optical specifications.
    """
    yaw = pose["yaw"] + ((pan - 0.5)*pose["pan_span"] if scanner else 0)
    pitch = pose["pitch"] + ((tilt - 0.5)*pose["tilt_span"] if scanner else 0)
    yaw, pitch = math.radians(yaw), math.radians(pitch)
    direction = (math.sin(yaw)*math.cos(pitch), math.cos(yaw)*math.cos(pitch), -math.sin(pitch))
    origin = (min(room[0], max(0, pose["x"])), min(room[1], max(0, pose["y"])), pose["height"])
    limits = (room[0], room[1], max(300.0, pose["height"]))
    candidates = []
    for i, component in enumerate(direction):
        if abs(component) < 1e-9:
            continue
        boundary = limits[i] if component > 0 else 0
        distance = (boundary-origin[i])/component
        if distance >= 0:
            candidates.append(distance)
    distance = min(candidates) if candidates else 0
    point = tuple(a+distance*b for a, b in zip(origin, direction))
    return point, distance


def decode(fixture, frame):
    """(level, rgb, pan, tilt) from the fixture's channels, read through its profile."""
    profile = profiles.get(fixture["profile"])
    offset = fixture["address"] - 1
    v = {}
    for i, job in enumerate(profile["channels"]):
        if offset + i < 512 and job not in v:
            v[job] = frame[offset + i]
    w = v.get("white", 0) / 255
    rgb = tuple(min(1.0, v.get(c, 0) / 255 + w) for c in ("red", "green", "blue"))
    if "color_wheel" in v:
        rgb = min(profile["color_wheel"], key=lambda slot: abs(slot[0] - v["color_wheel"]))[1]
    if "dimmer" in v:
        low, high = profile.get("dimmer_range", [0, 255])
        level = 0.0 if v["dimmer"] < low or high <= low else (v["dimmer"] - low) / (high - low)
    else:
        level = max(rgb)
        rgb = tuple(c / level for c in rgb) if level else rgb
    pan = (v.get("pan", 128) * 256 + v.get("pan_fine", 0)) / 65535
    tilt = (v.get("tilt", 128) * 256 + v.get("tilt_fine", 0)) / 65535
    return max(0.0, min(1.0, level)), tuple(rgb), pan, tilt


class MapCanvas(QtWidgets.QWidget):
    selected = QtCore.Signal(int)
    moved = QtCore.Signal()

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.dragging = False
        self.setMinimumSize(350, 350)
        self.setMouseTracking(True)

    def transform(self):
        width, depth = self.owner.room
        scale = min((self.width()-100)/width, (self.height()-100)/depth)
        return max(0.01, scale), (self.width()-width*scale)/2, (self.height()-depth*scale)/2

    def point(self, x, y):
        scale, ox, oy = self.transform()
        return QtCore.QPointF(ox+x*scale, oy+y*scale)

    def mousePressEvent(self, event):
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        distances = []
        for index, f in enumerate(self.owner.config["fixtures"]):
            pose = self.owner.poses[fixture_key(f)]
            pos = self.point(pose["x"], pose["y"])
            distances.append(((pos.x()-event.position().x())**2 +
                              (pos.y()-event.position().y())**2, index))
        if distances and min(distances)[0] <= 25**2:
            self.selected.emit(min(distances)[1])
            self.dragging = True

    def mouseMoveEvent(self, event):
        if not self.dragging:
            return
        scale, ox, oy = self.transform()
        pose = self.owner.current_pose()
        pose["x"] = min(self.owner.room[0], max(0, (event.position().x()-ox)/scale))
        pose["y"] = min(self.owner.room[1], max(0, (event.position().y()-oy)/scale))
        self.moved.emit()
        self.owner.clear_trails()
        self.update()

    def mouseReleaseEvent(self, event):
        self.dragging = False

    def paintEvent(self, event):
        owner = self.owner
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#0c141e"))
        scale, ox, oy = self.transform()
        width, depth = owner.room
        rect = QtCore.QRectF(ox, oy, width*scale, depth*scale)
        p.fillRect(rect, QtGui.QColor("#152332"))
        p.setPen(QtGui.QPen(QtGui.QColor("#223545"), 1))
        for x in range(0, int(width)+1, 50):
            p.drawLine(self.point(x, 0), self.point(x, depth))
        for y in range(0, int(depth)+1, 50):
            p.drawLine(self.point(0, y), self.point(width, y))
        p.save()
        p.setClipRect(rect)
        if owner.ceiling_image is not None and owner.show_ceiling.isChecked():
            x, y, w, h = owner.ceiling_rect
            p.setOpacity(0.45)
            p.drawImage(QtCore.QRectF(ox+x*scale, oy+y*scale, w*scale, h*scale), owner.ceiling_image)
            p.setOpacity(1)
        for index, f in enumerate(owner.config["fixtures"]):
            pose = owner.poses[fixture_key(f)]
            level, rgb, pan, tilt = decode(f, owner.frame)
            start = self.point(pose["x"], pose["y"])
            target, distance = hit_point(pose, pan, tilt, owner.room, moves(f))
            end = self.point(target[0], target[1])
            color = QtGui.QColor.fromRgbF(*(min(1, max(0, c))**(1/2.2) for c in rgb))
            if owner.show_trails.isChecked() and level > 0.001:
                path = QtGui.QPainterPath()
                for n, (x, y) in enumerate(owner.trails.get(fixture_key(f), [])):
                    pos = self.point(x, y)
                    path.moveTo(pos) if n == 0 else path.lineTo(pos)
                trail_color = QtGui.QColor(color)
                trail_color.setAlpha(90)
                p.setPen(QtGui.QPen(trail_color, 1.5))
                p.drawPath(path)
            if level > 0.001:
                radius = min(120, max(3, distance*math.tan(math.radians(pose["beam"])/2))) * scale
                dx, dy = end.x()-start.x(), end.y()-start.y()
                length = max(1, math.hypot(dx, dy))
                perpendicular = QtCore.QPointF(-dy/length*radius, dx/length*radius)
                fill = QtGui.QColor(color)
                fill.setAlpha(round(45*level))
                p.setPen(QtCore.Qt.PenStyle.NoPen)
                p.setBrush(fill)
                p.drawPolygon(QtGui.QPolygonF([start, end+perpendicular, end-perpendicular]))
                glow = QtGui.QRadialGradient(end, radius)
                fill.setAlpha(round(200*level))
                glow.setColorAt(0, fill)
                fill.setAlpha(0)
                glow.setColorAt(1, fill)
                p.setBrush(QtGui.QBrush(glow))
                p.drawEllipse(end, radius, radius)
                if moves(f):
                    color.setAlpha(round(255*level))
                    p.setPen(QtGui.QPen(color, 2))
                    p.drawLine(start, end)
        p.restore()
        p.setPen(QtGui.QPen(QtGui.QColor("#7293ab"), 1))
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.drawRect(rect)
        for index, f in enumerate(owner.config["fixtures"]):
            pose = owner.poses[fixture_key(f)]
            pos = self.point(pose["x"], pose["y"])
            level, rgb, _, _ = decode(f, owner.frame)
            p.setPen(QtGui.QPen(QtGui.QColor("#ffffff" if index == owner.selection.currentIndex() else "#7791a7"),
                               3 if index == owner.selection.currentIndex() else 1))
            p.setBrush(QtGui.QColor.fromRgbF(*(c*max(0.12, level) for c in rgb)))
            if f["group"] == "wash":
                p.drawEllipse(pos, 9, 9)
            else:
                p.drawRect(QtCore.QRectF(pos.x()-9, pos.y()-9, 18, 18))
            label = f"{f['name']}  @{f['address']}"
            text_width = p.fontMetrics().horizontalAdvance(label)
            tx = min(self.width()-text_width-8, max(8, pos.x()+14))
            ty = pos.y()-14 if pos.y() > self.height()-60 else pos.y()+25
            p.setPen(QtGui.QColor("#dce9f3"))
            p.drawText(QtCore.QPointF(tx, ty), label)
        p.setPen(QtGui.QColor("#b1c7d9"))
        p.drawText(QtCore.QPointF(ox, max(18, oy-20)),
                   f"TOP VIEW   {width/100:.2f} × {depth/100:.2f} m   ·   50 cm grid")
        p.drawText(QtCore.QPointF(ox, min(self.height()-12, oy+depth*scale+30)),
                   "Drag a fixture to place it · beam shapes are illustrative")


class FixtureMap(QtWidgets.QWidget):
    def __init__(self, room, path=None):
        super().__init__()
        self.room = tuple(room)
        self.path = pathlib.Path(path) if path else pathlib.Path.home()/".lightceiling"/"fixture-map.json"
        self.config = default_config()
        self.config["fixtures"].append(new_fixture("keobin16", "Wall laser", 200))
        self.engine = Engine(self.config)
        self.config = self.engine.config
        self.frame = bytes(512)
        self.poses = {}
        self.trails = {}
        self.last_update = -1e9
        self.ceiling_image = None
        self.ceiling_rect = (0, 0, 1, 1)
        self.ensure_poses()
        root = QtWidgets.QVBoxLayout(self)
        self.status = QtWidgets.QLabel("Room looks preview · no hardware output")
        root.addWidget(self.status)
        controls = QtWidgets.QHBoxLayout()
        self.look = QtWidgets.QComboBox()
        self.look.addItems([LOOK_NAMES[k] for k in LOOKS])
        self.look.setCurrentText(LOOK_NAMES[self.engine.look])
        self.look.currentIndexChanged.connect(
            lambda i: self.engine.set_look(LOOKS[i], time.monotonic()))
        controls.addWidget(QtWidgets.QLabel("Look"))
        controls.addWidget(self.look)
        self.toggles = {}
        for label, attr in (("Auto", "auto"), ("Rainbow", "chase"), ("Strobe", "strobe"),
                            ("Blackout", "blackout")):
            box = QtWidgets.QCheckBox(label)
            self.toggles[attr] = box
            if attr == "auto":
                box.toggled.connect(lambda on: self.engine.set_auto(on, time.monotonic()))
            else:
                box.toggled.connect(lambda on, a=attr: setattr(self.engine, a, on))
            controls.addWidget(box)
        self.brightness = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.brightness.setRange(0, 100)
        self.brightness.setValue(round(self.engine.brightness * 100))
        self.brightness.valueChanged.connect(lambda v: setattr(self.engine, "brightness", v / 100))
        controls.addWidget(QtWidgets.QLabel("Brightness (mod wheel)"))
        controls.addWidget(self.brightness, 1)
        root.addLayout(controls)
        middle = QtWidgets.QHBoxLayout()
        self.canvas = MapCanvas(self)
        middle.addWidget(self.canvas, 1)
        editor = QtWidgets.QWidget()
        editor.setMaximumWidth(235)
        form = QtWidgets.QFormLayout(editor)
        self.selection = QtWidgets.QComboBox()
        self.selection.addItems([f["name"] for f in self.config["fixtures"]])
        self.selection.currentIndexChanged.connect(self.refresh_fields)
        form.addRow("Fixture", self.selection)
        self.fields = {}
        bounds = dict(x=(0, room[0], " cm"), y=(0, room[1], " cm"), height=(1, 10000, " cm"),
                      yaw=(-360, 360, "°"), pitch=(-89, 89, "°"), beam=(1, 100, "°"),
                      pan_span=(0, 360, "°"), tilt_span=(0, 180, "°"))
        for key, (low, high, suffix) in bounds.items():
            widget = QtWidgets.QDoubleSpinBox()
            widget.setRange(low, high)
            widget.setDecimals(1)
            widget.setSuffix(suffix)
            widget.valueChanged.connect(lambda value, k=key: self.edit_pose(k, value))
            self.fields[key] = widget
            form.addRow(key.replace("_", " ").title(), widget)
        self.show_ceiling = QtWidgets.QCheckBox("Ceiling overlay")
        self.show_ceiling.setChecked(True)
        self.show_trails = QtWidgets.QCheckBox("Sweep trails")
        self.show_trails.setChecked(True)
        for widget in (self.show_ceiling, self.show_trails):
            widget.toggled.connect(lambda checked: self.canvas.update())
            form.addRow(widget)
        for label, callback in (("Save placement", self.save_map), ("Load placement…", self.load_map),
                                ("Save placement as…", self.save_as)):
            button = QtWidgets.QPushButton(label)
            button.clicked.connect(callback)
            form.addRow(button)
        note = QtWidgets.QLabel("Yaw 0° faces down the map (+Y). Positive pitch aims toward the floor. "
            "Pan/tilt spans and beam widths are editable approximations, not calibrated optics. "
            "Placement changes only this preview.")
        note.setWordWrap(True)
        form.addRow(note)
        middle.addWidget(editor)
        root.addLayout(middle, 1)
        self.canvas.selected.connect(self.selection.setCurrentIndex)
        self.canvas.moved.connect(self.refresh_fields)
        self.refresh_fields()
        if self.path.exists():
            try:
                self.read_map(self.path)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                self.status.setText(f"Map not loaded: {exc}")

    def ensure_poses(self):
        for index, f in enumerate(self.config["fixtures"]):
            pose = self.poses.setdefault(fixture_key(f), placement(index, f, *self.room))
            pose["x"] = min(self.room[0], max(0, pose["x"]))
            pose["y"] = min(self.room[1], max(0, pose["y"]))

    def clear_trails(self):
        self.trails.clear()

    def current_pose(self):
        index = max(0, self.selection.currentIndex())
        return self.poses[fixture_key(self.config["fixtures"][index])]

    def refresh_fields(self, *_):
        pose = self.current_pose()
        for key, widget in self.fields.items():
            widget.blockSignals(True)
            widget.setValue(pose[key])
            widget.blockSignals(False)
        scanner = moves(self.config["fixtures"][max(0, self.selection.currentIndex())])
        self.fields["pan_span"].setEnabled(scanner)
        self.fields["tilt_span"].setEnabled(scanner)
        self.canvas.update()

    def edit_pose(self, key, value):
        self.current_pose()[key] = value
        self.clear_trails()
        self.canvas.update()

    def set_palette(self, colors):
        self.engine.set_palette(colors)

    def advance(self, cue, image, rect, room, now=None):
        now = time.monotonic() if now is None else now
        if now - self.last_update < 1/30:
            return
        self.last_update = now
        if tuple(room) != self.room:
            self.room = tuple(room)
            self.ensure_poses()
            self.fields["x"].setMaximum(room[0])
            self.fields["y"].setMaximum(room[1])
            self.refresh_fields()
        self.engine.cue.feed(cue, now)
        self.frame = self.engine.render(now)
        look = LOOK_NAMES[self.engine.current_look()]
        self.status.setText(f"Room look: {look}{' (Auto)' if self.engine.auto else ''} · "
                            "colours from the ceiling palette · no hardware output")
        for f in self.config["fixtures"]:
            key = fixture_key(f)
            level, _, pan, tilt = decode(f, self.frame)
            if level <= 0.001:
                self.trails.pop(key, None)
            elif moves(f):
                target, _ = hit_point(self.poses[key], pan, tilt, self.room)
                self.trails.setdefault(key, collections.deque(maxlen=90)).append(target[:2])
        if self.isVisible():
            pixels = np.ascontiguousarray(image, dtype=np.uint8)
            h, w, _ = pixels.shape
            self.ceiling_image = QtGui.QImage(pixels.data, w, h, pixels.strides[0],
                                            QtGui.QImage.Format.Format_RGB888).copy()
            self.ceiling_rect = tuple(rect)
            self.canvas.update()

    def save_map(self):
        try:
            data = validate_map(dict(version=1, placements=self.poses))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
            temporary.replace(self.path)
            self.status.setText(f"Saved placement: {self.path}")
        except (ValueError, OSError) as exc:
            QtWidgets.QMessageBox.warning(self, "Fixture map", str(exc))

    def save_as(self):
        name, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save fixture map", str(self.path), "JSON (*.json)")
        if name:
            self.path = pathlib.Path(name)
            self.save_map()

    def read_map(self, path):
        data = validate_map(json.loads(pathlib.Path(path).read_text(encoding="utf-8")))
        self.poses = data["placements"]
        self.path = pathlib.Path(path)
        self.ensure_poses()
        self.clear_trails()
        self.refresh_fields()

    def load_map(self):
        name, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load fixture map", str(self.path), "JSON (*.json)")
        if name:
            try:
                self.read_map(name)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                QtWidgets.QMessageBox.warning(self, "Fixture map", str(exc))

"""Builds the shared C++ effect library into a DLL and wraps its C API (native/lc_capi.cpp).

Windows locks a loaded DLL, so every build gets a new file name; the previous DLL is
unloaded and deleted once the new one is running.
"""

import ctypes
import os
import pathlib
import shutil
import subprocess
import time

import numpy as np

SIM_DIR = pathlib.Path(__file__).resolve().parent
ROOT = SIM_DIR.parent
EFFECTS_SRC = ROOT / "effects" / "src"
CAPI = SIM_DIR / "native" / "lc_capi.cpp"
SURFACE = SIM_DIR / "native" / "surface.cpp"  # simulator-only image drawing (render.py)
BUILD_DIR = SIM_DIR / "build"

API_VERSION = 11
FEATURE_NAMES = ("level", "bass", "mid", "treble", "bass_rise", "mid_rise", "treble_rise", "total_flux",
                 "onset", "onset_strength", "seconds_since_onset", "bass_hit", "seconds_since_bass_hit",
                 "kick_prob", "snare_prob", "hat_prob", "kick_hit", "snare_hit", "hat_hit",
                 "seconds_since_kick_hit", "seconds_since_snare_hit", "seconds_since_hat_hit")
SMART_APP_CONTROL_BLOCK = 0xC0E90002


class BuildError(Exception):
    pass


def find_gpp():
    exe = shutil.which("g++")
    if exe:
        return exe
    if os.name == "nt":
        portable = BUILD_DIR / "winlibs" / "mingw64" / "bin" / "g++.exe"
        if portable.is_file():
            return str(portable)
        packages = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        for candidate in packages.glob("BrechtSanders.WinLibs*/mingw64/bin/g++.exe"):
            return str(candidate)
    return None

def watched_files():
    return [CAPI, SURFACE, *EFFECTS_SRC.rglob("*.cpp"), *EFFECTS_SRC.rglob("*.h")]


def newest_source_mtime():
    return max(f.stat().st_mtime for f in watched_files())


def build():
    """Compile a fresh DLL. Returns (path, warnings); raises BuildError with compiler output."""
    gpp = find_gpp()
    if not gpp:
        raise BuildError("g++ not found. Install WinLibs: winget install BrechtSanders.WinLibs.POSIX.UCRT")
    BUILD_DIR.mkdir(exist_ok=True)
    suffix = ".dll" if os.name == "nt" else ".so"
    out = BUILD_DIR / f"lc_effects_{time.time_ns()}{suffix}"
    sources = [CAPI, SURFACE, *sorted(EFFECTS_SRC.rglob("*.cpp"))]
    link_flag = "-static" if os.name == "nt" else "-fPIC"
    cmd = [gpp, "-std=c++17", "-O2", "-Wall", "-Wextra", "-shared", link_flag,
       "-I", str(EFFECTS_SRC), *map(str, sources), "-o", str(out)]
    env = dict(os.environ)
    env["PATH"] = str(pathlib.Path(gpp).parent) + os.pathsep + env.get("PATH", "")  # g++ needs its own DLLs
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        if result.returncode & 0xFFFFFFFF == SMART_APP_CONTROL_BLOCK:
            raise BuildError("g++ was blocked by Windows Smart App Control (0xC0E90002).")
        raise BuildError(result.stderr.strip() or f"g++ exited with code {result.returncode}")
    return out, result.stderr.strip()


def remove_stale_builds(keep=()):
    keep = {pathlib.Path(p).resolve() for p in keep}
    suffix = ".dll" if os.name == "nt" else ".so"
    for dll in BUILD_DIR.glob(f"lc_effects_*{suffix}"):
        if dll.resolve() not in keep:
            try:
                dll.unlink()
            except OSError:
                pass  # still loaded by another process


class _Grid(ctypes.Structure):
    _fields_ = [("strip_count", ctypes.c_int), ("leds_per_strip", ctypes.c_int),
                ("pitch_cm", ctypes.c_float), ("spacing_cm", ctypes.c_float),
                ("origin_x_cm", ctypes.c_float), ("origin_y_cm", ctypes.c_float),
                ("vertical", ctypes.c_int), ("serpentine", ctypes.c_int), ("outputs", ctypes.c_int),
                ("reverse_strips", ctypes.c_int), ("reverse_along", ctypes.c_int)]


class Engine:
    """One loaded copy of the effect DLL."""

    def __init__(self, dll_path):
        self.path = pathlib.Path(dll_path)
        self._lib = ctypes.CDLL(str(self.path))
        lib = self._lib
        f, i, c, p = ctypes.c_float, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER
        lib.lc_api_version.restype = i
        lib.lc_set_grid.argtypes = [p(_Grid)]
        lib.lc_set_grid.restype = i
        lib.lc_led_info.argtypes = [p(f), p(i), p(i)]
        lib.lc_effect_count.restype = i
        lib.lc_effect_name.argtypes = [i]
        lib.lc_effect_name.restype = c
        lib.lc_effect_description.argtypes = [i]
        lib.lc_effect_description.restype = c
        lib.lc_select_effect.argtypes = [i]
        lib.lc_param_count.restype = i
        lib.lc_param_info.argtypes = [i, p(c), p(c), p(f), p(f), p(f), p(f), p(f)]
        lib.lc_set_param.argtypes = [i, f]
        lib.lc_set_param.restype = f
        lib.lc_render.argtypes = [ctypes.c_double, f, p(f), p(f), i, f, f, p(ctypes.c_ubyte)]
        lib.lc_render.restype = i
        lib.lc_push_audio.argtypes = [f, p(f), p(f), p(f), i, f]
        lib.lc_render_frame.argtypes = [ctypes.c_double, f, f, p(ctypes.c_ubyte)]
        lib.lc_render_frame.restype = i
        lib.lc_features.argtypes = [p(f), i]
        lib.lc_features.restype = i
        lib.lc_dmx_cue.argtypes = [p(ctypes.c_uint), p(f)]
        lib.lc_dmx_cue.restype = None
        lib.lc_sample_colors.argtypes = [p(f), p(f), i]
        lib.lc_sample_colors.restype = None
        lib.lc_set_strobe.argtypes = [i]
        lib.lc_set_strobe_bpm.argtypes = [f]
        lib.lc_set_strobe_bpm.restype = f
        lib.lc_strobe.argtypes = [p(f), i]
        lib.lc_strobe.restype = i
        lib.lc_catalog_hash.restype = ctypes.c_uint
        lib.lc_effect_trigger_label.argtypes = [i]
        lib.lc_effect_trigger_label.restype = c
        lib.lc_effect_signature_palette.argtypes = [i]
        lib.lc_effect_signature_palette.restype = i
        lib.lc_effect_plays_in_silence.argtypes = [i]
        lib.lc_effect_plays_in_silence.restype = i
        lib.lc_palette_count.restype = i
        lib.lc_palette_name.argtypes = [i]
        lib.lc_palette_name.restype = c
        lib.lc_palette_colors.argtypes = [i, p(f), i]
        lib.lc_palette_colors.restype = i
        lib.lc_set_palette.argtypes = [i]
        lib.lc_set_custom_palette.argtypes = [c, p(ctypes.c_uint), i]
        lib.lc_set_custom_palette.restype = i
        lib.lc_set_color_mode.argtypes = [i]
        lib.lc_set_color_cycle_s.argtypes = [f]
        lib.lc_set_color_cycle_s.restype = f
        lib.lc_set_trigger.argtypes = [i, f]
        lib.lc_analyzer_param_count.restype = i
        lib.lc_analyzer_param_info.argtypes = [i, p(c), p(f), p(f), p(f)]
        lib.lc_analyzer_param_info.restype = i
        lib.lc_set_analyzer_param.argtypes = [i, f]
        lib.lc_set_analyzer_param.restype = f
        lib.lc_color.argtypes = [p(f), i]
        lib.lc_color.restype = i
        lib.lc_surface_splat.argtypes = [p(f), i, p(i), p(f), i, i, p(f)]
        lib.lc_surface_tone.argtypes = [p(f), i, f, p(ctypes.c_ubyte), i, p(ctypes.c_ubyte)]
        if lib.lc_api_version() != API_VERSION:
            raise BuildError(f"DLL API version {lib.lc_api_version()} != {API_VERSION}")
        self.led_count = 0
        self._out = np.zeros(0, np.uint8)
        self._features = np.zeros(len(FEATURE_NAMES), np.float32)
        self._strobe = np.zeros(5, np.float32)

    def close(self):
        if os.name == "nt" and self._lib is not None:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.FreeLibrary.argtypes = [ctypes.c_void_p]
            kernel32.FreeLibrary(self._lib._handle)
        self._lib = None
        try:
            self.path.unlink()
        except OSError:
            pass

    def set_grid(self, grid):
        g = _Grid(grid["strip_count"], grid["leds_per_strip"], grid["pitch_cm"], grid["spacing_cm"],
                  grid["origin_x_cm"], grid["origin_y_cm"], int(grid["vertical"]), int(grid["serpentine"]),
                  grid["outputs"], int(grid.get("reverse_strips", False)),
                  int(grid.get("reverse_along", False)))
        n = self._lib.lc_set_grid(ctypes.byref(g))
        if n < 0:
            raise ValueError("invalid layout (needs at least 1 strip, 1 LED and 1-255 outputs)")
        self.led_count = n
        self._out = np.zeros(3 * n, np.uint8)
        return n

    def led_info(self):
        n = self.led_count
        xy = np.zeros(2 * n, np.float32)
        strip = np.zeros(n, np.int32)
        output = np.zeros(n, np.int32)
        self._lib.lc_led_info(_ptr(xy, ctypes.c_float), _ptr(strip, ctypes.c_int), _ptr(output, ctypes.c_int))
        return xy.reshape(n, 2), strip, output

    def effects(self):
        return [(self._lib.lc_effect_name(k).decode(), self._lib.lc_effect_description(k).decode())
                for k in range(self._lib.lc_effect_count())]

    def select_effect(self, index):
        self._lib.lc_select_effect(index)

    def params(self):
        out = []
        for k in range(self._lib.lc_param_count()):
            name, desc = ctypes.c_char_p(), ctypes.c_char_p()
            vals = [ctypes.c_float() for _ in range(5)]
            self._lib.lc_param_info(k, ctypes.byref(name), ctypes.byref(desc), *map(ctypes.byref, vals))
            value, lo, hi, default, step = (v.value for v in vals)
            out.append(dict(name=name.value.decode(), description=desc.value.decode(), value=value,
                            min=lo, max=hi, default=default, step=step))
        return out

    def set_param(self, index, value):
        return self._lib.lc_set_param(index, float(value))

    def push_audio(self, dt_s, left, right, agc_ref_db, vocal=None):
        """One audio analysis frame; dt_s is the time since the previous audio frame. vocal: the
        32 vocal-estimate bands (dsp.BandProcessor.vocal), or None if the source has none."""
        left = np.ascontiguousarray(left, np.float32)
        right = np.ascontiguousarray(right, np.float32)
        vocal_ptr = None
        if vocal is not None:
            vocal = np.ascontiguousarray(vocal, np.float32)
            vocal_ptr = _ptr(vocal, ctypes.c_float)
        self._lib.lc_push_audio(dt_s, _ptr(left, ctypes.c_float), _ptr(right, ctypes.c_float), vocal_ptr, len(left),
                                agc_ref_db)

    def render_frame(self, time_s, dt_s, brightness):
        """One LED frame from the latest audio. Returns (led_count, 3) uint8, reused by the next call."""
        self._lib.lc_render_frame(time_s, dt_s, brightness, _ptr(self._out, ctypes.c_ubyte))
        return self._out.reshape(-1, 3)

    def render(self, time_s, dt_s, left, right, agc_ref_db, brightness):
        """Lock-step: one audio frame and one LED frame. Returns (led_count, 3) uint8 LED values."""
        left = np.ascontiguousarray(left, np.float32)
        right = np.ascontiguousarray(right, np.float32)
        self._lib.lc_render(time_s, dt_s, _ptr(left, ctypes.c_float), _ptr(right, ctypes.c_float), len(left),
                            agc_ref_db, brightness, _ptr(self._out, ctypes.c_ubyte))
        return self._out.reshape(-1, 3)

    def catalog_hash(self):
        """Fingerprint of the effects and parameters in this build (lc::catalogHash)."""
        return int(self._lib.lc_catalog_hash())

    def effect_extras(self):
        """Per effect: dict(trigger label or "", signature palette index or -1, plays_in_silence)."""
        return [dict(trigger=self._lib.lc_effect_trigger_label(k).decode(),
                     signature_palette=self._lib.lc_effect_signature_palette(k),
                     plays_in_silence=bool(self._lib.lc_effect_plays_in_silence(k)))
                for k in range(self._lib.lc_effect_count())]

    def palettes(self):
        """[(name, (16, 3) float32 linear-light colours)] in index order."""
        out = []
        for k in range(self._lib.lc_palette_count()):
            colors = np.zeros(48, np.float32)
            self._lib.lc_palette_colors(k, _ptr(colors, ctypes.c_float), 48)
            out.append((self._lib.lc_palette_name(k).decode(), colors.reshape(16, 3)))
        return out

    def set_custom_palette(self, name, colors):
        """Replace the run-time palette: name and 2-6 0xRRGGBB ints. Returns True if accepted."""
        arr = (ctypes.c_uint * len(colors))(*[int(c) for c in colors])
        return bool(self._lib.lc_set_custom_palette(name.encode(), arr, len(colors)))

    def set_palette(self, index):
        """Choose the global palette; recolours whatever is running (lc::Show::setPalette)."""
        self._lib.lc_set_palette(int(index))

    def set_color_mode(self, mode):
        """0 defaults, 1 hold, 2 random, 3 cycle (lc::Show::ColorMode)."""
        self._lib.lc_set_color_mode(int(mode))

    def set_color_cycle_s(self, seconds):
        return self._lib.lc_set_color_cycle_s(float(seconds))

    def set_trigger(self, down, velocity=1.0):
        """Manual trigger (pad B8): press with a velocity 0-1, release with down=False."""
        self._lib.lc_set_trigger(1 if down else 0, float(velocity))

    def color(self):
        """dict(palette, active, mode, cycle_s, trigger_held)."""
        v = np.zeros(5, np.float32)
        self._lib.lc_color(_ptr(v, ctypes.c_float), 5)
        return dict(palette=int(v[0]), active=int(v[1]), mode=int(v[2]), cycle_s=float(v[3]),
                    trigger_held=bool(v[4]))

    def analyzer_params(self):
        """The audio analyzer's tuning: [dict(name, value, min, max)] (lc::AnalyzerTuning)."""
        out = []
        for k in range(self._lib.lc_analyzer_param_count()):
            name = ctypes.c_char_p()
            vals = [ctypes.c_float() for _ in range(3)]
            self._lib.lc_analyzer_param_info(k, ctypes.byref(name), *map(ctypes.byref, vals))
            out.append(dict(name=name.value.decode(), value=vals[0].value, min=vals[1].value, max=vals[2].value))
        return out

    def set_analyzer_param(self, name, value):
        """Set one analyzer tuning value by name; returns the value applied (clamped)."""
        names = [p["name"] for p in self.analyzer_params()]
        return self._lib.lc_set_analyzer_param(names.index(name), float(value))

    def set_strobe(self, on):
        """Turn the manual strobe overlay on or off (lc::Show)."""
        self._lib.lc_set_strobe(1 if on else 0)

    def set_strobe_bpm(self, bpm):
        """Set the strobe rate; returns the value after Show's safety clamp."""
        return self._lib.lc_set_strobe_bpm(float(bpm))

    def strobe(self):
        """Strobe state: on, bpm, flashing (this frame), min_bpm, max_bpm."""
        self._lib.lc_strobe(_ptr(self._strobe, ctypes.c_float), len(self._strobe))
        on, bpm, flashing, lo, hi = self._strobe.tolist()
        return dict(on=on >= 0.5, bpm=bpm, flashing=flashing >= 0.5, min_bpm=lo, max_bpm=hi)

    def surface_splat(self, rgb, index, weight, light):
        """render.py's diffuser splat: rgb (n, 3) float32 0-255 -> light (h, w, 3) float32."""
        k = len(weight)
        self._lib.lc_surface_splat(_ptr(rgb, ctypes.c_float), len(rgb), _ptr(index, ctypes.c_int),
                                   _ptr(weight, ctypes.c_float), k, light.shape[0] * light.shape[1],
                                   _ptr(light, ctypes.c_float))

    def surface_tone(self, light, scale, lut, out):
        """render.py's tone mapping: light (h, w, 3) float32 * scale -> out (h, w, 3) uint8 sRGB."""
        self._lib.lc_surface_tone(_ptr(light, ctypes.c_float), light.shape[0] * light.shape[1], scale,
                                  _ptr(lut, ctypes.c_ubyte), len(lut), _ptr(out, ctypes.c_ubyte))

    def features(self):
        """Audio features from the last render, as a dict (see lc::AudioFeatures)."""
        self._lib.lc_features(_ptr(self._features, ctypes.c_float), len(self._features))
        return dict(zip(FEATURE_NAMES, self._features.tolist()))

    def dmx_cue(self):
        counters = (ctypes.c_uint * 2)()
        values = (ctypes.c_float * 5)()
        self._lib.lc_dmx_cue(counters, values)
        return list(counters) + list(values)

    def sample_colors(self, points):
        xy = np.ascontiguousarray(points, dtype=np.float32).reshape(-1, 2)
        rgb = np.empty((len(xy), 3), dtype=np.float32)
        self._lib.lc_sample_colors(_ptr(xy, ctypes.c_float), _ptr(rgb, ctypes.c_float), len(xy))
        return rgb.tolist()


def _ptr(array, ctype):
    return array.ctypes.data_as(ctypes.POINTER(ctype))

#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>

namespace lc {

constexpr float kPi = 3.14159265358979f;

inline float clamp01(float v) { return v < 0.0f ? 0.0f : (v > 1.0f ? 1.0f : v); }
inline float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
inline float maxf(float a, float b) { return a > b ? a : b; }
inline float minf(float a, float b) { return a < b ? a : b; }

// Linear-light color: 1.0 = LED channel fully on. LED PWM is linear in light,
// so these values map straight to LED duty cycle (see toBytes).
struct Rgb {
  float r, g, b;
};

inline Rgb operator*(Rgb c, float k) { return {c.r * k, c.g * k, c.b * k}; }
inline Rgb operator+(Rgb a, Rgb b) { return {a.r + b.r, a.g + b.g, a.b + b.b}; }
// a -> b as t goes 0 -> 1
inline Rgb mixRgb(Rgb a, Rgb b, float t) { return {a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t}; }
inline Rgb& operator+=(Rgb& a, Rgb b) {
  a.r += b.r;
  a.g += b.g;
  a.b += b.b;
  return a;
}

// hue wraps around 0-1; sat and val are 0-1 (val is linear light).
Rgb hsv(float hue, float sat, float val);

// Linear float colors -> 8-bit RGB LED values, scaled by master brightness.
// out must hold 3 * count bytes.
void toBytes(const Rgb* in, size_t count, float brightness, uint8_t* out);

constexpr uint8_t kMaxBands = 64;

// Processed band levels from the Visualizer DSP chain (0-1 per band, bass first).
struct AudioFrame {
  uint8_t numBands = 0;
  float left[kMaxBands] = {};
  float right[kMaxBands] = {};
  // The vocal estimate (measureVocal() in Visualizer.ino, sim/dsp.py): the sustained part of the
  // mix below 8 kHz, on the same 0-1 scale as left/right. All 0 when the source has none
  // (synthetic music, recordings, the Teensy's band stream).
  float vocal[kMaxBands] = {};
  float agcRefDb = -40.0f;
};

struct Palette;  // lc/Palette.h

struct RenderContext {
  double timeS = 0;  // seconds since start
  float dtS = 0;     // seconds since the previous LED frame
  uint32_t frame = 0;
  // Audio runs on its own clock (~86 frames/s from the Visualizer); LED frames usually come
  // faster. Between audio frames the effect sees the same bands and features again.
  bool audioFresh = false;  // a new audio frame arrived since the previous LED frame
  float audioAgeS = 0;      // seconds since the latest audio frame arrived

  // The colours to use (lc::Show's active palette, mid-fade when it changes). Read it with
  // paletteOf(ctx), which also works outside Show.
  const Palette* palette = nullptr;

  // Manual trigger (control panel pad B8), for effects that declare a triggerLabel().
  // Press and release are each delivered on exactly one LED frame, like onsets.
  bool triggerPressed = false;
  bool triggerReleased = false;
  bool triggerHeld = false;       // the pad is down right now
  float triggerVelocity = 0;      // 0-1, from the latest press
};

// A tunable effect parameter. Self-describing so UIs can build controls automatically.
struct Param {
  const char* name;
  const char* description;
  float minValue;
  float maxValue;
  float defaultValue;
  float step;  // 0 = continuous; 1 = integer or on/off toggle
  float value;
};

inline Param makeParam(const char* name, const char* description, float minValue, float maxValue,
                       float defaultValue, float step = 0.0f) {
  return Param{name, description, minValue, maxValue, defaultValue, step, defaultValue};
}

}  // namespace lc

// C API over the shared effect library, built into a Windows DLL that the
// simulator loads with ctypes (see sim/native.py). All effect behaviour lives in
// lc::Show so the Teensy firmware can run the exact same path.

#include "LightCeilingEffects.h"

#ifdef _WIN32
#define LC_API extern "C" __declspec(dllexport)
#else
#define LC_API extern "C" __attribute__((visibility("default")))
#endif

namespace {
lc::Show show;
lc::AudioFrame audio;
}  // namespace

struct lc_grid {
  int strip_count;
  int leds_per_strip;
  float pitch_cm;
  float spacing_cm;
  float origin_x_cm;
  float origin_y_cm;
  int vertical;
  int serpentine;
  int outputs;
  int reverse_strips;
  int reverse_along;
};

// Order of the values written by lc_features().
enum {
  LC_F_LEVEL, LC_F_BASS, LC_F_MID, LC_F_TREBLE, LC_F_BASS_RISE, LC_F_MID_RISE, LC_F_TREBLE_RISE,
  LC_F_TOTAL_FLUX, LC_F_ONSET, LC_F_ONSET_STRENGTH, LC_F_SINCE_ONSET, LC_F_BASS_HIT, LC_F_SINCE_BASS_HIT,
  LC_F_KICK_PROB, LC_F_SNARE_PROB, LC_F_HAT_PROB, LC_F_KICK_HIT, LC_F_SNARE_HIT, LC_F_HAT_HIT,
  LC_F_SINCE_KICK_HIT, LC_F_SINCE_SNARE_HIT, LC_F_SINCE_HAT_HIT,
  LC_F_COUNT
};

LC_API int lc_api_version(void) { return 11; }

LC_API void lc_sample_colors(const float* xy, float* rgb, int count) {
  for (int i = 0; i < count; ++i) {
    const lc::Rgb color = show.sampleColor(xy[i*2], xy[i*2+1]);
    rgb[i*3] = color.r; rgb[i*3+1] = color.g; rgb[i*3+2] = color.b;
  }
}

// Fingerprint of the effects and parameters this build offers (see lc/Catalog.h).
LC_API unsigned int lc_catalog_hash(void) { return lc::catalogHash(); }

LC_API void lc_dmx_cue(unsigned int* counters, float* values) {
  counters[0] = show.audioSequence();
  counters[1] = show.bassHitCount();
  const lc::Rgb c = show.cueColor();
  values[0] = show.bassHitAge();
  values[1] = show.features().bass;
  values[2] = c.r; values[3] = c.g; values[4] = c.b;
}

// Returns the LED count, or -1 for an invalid config.
LC_API int lc_set_grid(const lc_grid* g) {
  if (g->strip_count <= 0 || g->strip_count > 65535 || g->leds_per_strip <= 0 || g->leds_per_strip > 65535 ||
      g->outputs <= 0 || g->outputs > 255)
    return -1;
  lc::GridConfig c;
  c.stripCount = static_cast<uint16_t>(g->strip_count);
  c.ledsPerStrip = static_cast<uint16_t>(g->leds_per_strip);
  c.pitchCm = g->pitch_cm;
  c.spacingCm = g->spacing_cm;
  c.originXCm = g->origin_x_cm;
  c.originYCm = g->origin_y_cm;
  c.axis = g->vertical ? lc::StripAxis::Vertical : lc::StripAxis::Horizontal;
  c.serpentine = g->serpentine != 0;
  c.reverseStrips = g->reverse_strips != 0;
  c.reverseAlong = g->reverse_along != 0;
  c.outputs = static_cast<uint8_t>(g->outputs);
  return show.setGrid(c) ? static_cast<int>(show.layout().size()) : -1;
}

// Fills xy (2 per LED), strip and output arrays sized for the LED count.
LC_API int lc_led_info(float* xy, int* strip, int* output) {
  const lc::Layout& layout = show.layout();
  for (size_t i = 0; i < layout.size(); i++) {
    xy[2 * i] = layout[i].x;
    xy[2 * i + 1] = layout[i].y;
    strip[i] = layout[i].strip;
    output[i] = layout[i].output;
  }
  return static_cast<int>(layout.size());
}

LC_API int lc_effect_count(void) { return lc::effectCount(); }
LC_API const char* lc_effect_name(int i) { return i >= 0 && i < lc::effectCount() ? lc::effectAt(i)->name() : ""; }
LC_API const char* lc_effect_description(int i) {
  return i >= 0 && i < lc::effectCount() ? lc::effectAt(i)->description() : "";
}

// Label of the effect's manual trigger (pad B8), or "" if it has none.
LC_API const char* lc_effect_trigger_label(int i) {
  if (i < 0 || i >= lc::effectCount()) return "";
  const char* label = lc::effectAt(i)->triggerLabel();
  return label ? label : "";
}

// Index of the palette the effect is designed around, or -1 if it follows the global colours.
LC_API int lc_effect_signature_palette(int i) {
  return i >= 0 && i < lc::effectCount() ? lc::effectAt(i)->signaturePalette() : -1;
}

// 1 if the effect is meant to keep glowing with no music (lc::Effect::playsInSilence).
LC_API int lc_effect_plays_in_silence(int i) {
  return i >= 0 && i < lc::effectCount() && lc::effectAt(i)->playsInSilence() ? 1 : 0;
}

LC_API int lc_select_effect(int i) {
  return i >= 0 && i < lc::effectCount() && show.selectEffect(static_cast<uint8_t>(i)) ? 0 : -1;
}

LC_API int lc_param_count(void) { return show.effect()->paramCount(); }

LC_API int lc_param_info(int i, const char** name, const char** description, float* value, float* minValue,
                         float* maxValue, float* defaultValue, float* step) {
  lc::Effect* effect = show.effect();
  if (i < 0 || i >= effect->paramCount()) return -1;
  const lc::Param& prm = effect->param(static_cast<uint8_t>(i));
  *name = prm.name;
  *description = prm.description;
  *value = prm.value;
  *minValue = prm.minValue;
  *maxValue = prm.maxValue;
  *defaultValue = prm.defaultValue;
  *step = prm.step;
  return 0;
}

// Returns the value actually applied (clamped and snapped).
LC_API float lc_set_param(int i, float value) {
  lc::Effect* effect = show.effect();
  if (i < 0 || i >= effect->paramCount()) return 0;
  effect->setParam(static_cast<uint8_t>(i), value);
  return effect->param(static_cast<uint8_t>(i)).value;
}

// One audio analysis frame (lc::Show::pushAudio); dt_s is the time since the previous audio frame.
// vocal may be null (the source has no vocal estimate): the frame's vocal bands are then 0.
LC_API void lc_push_audio(float dt_s, const float* left, const float* right, const float* vocal, int num_bands,
                          float agc_ref_db) {
  if (num_bands > lc::kMaxBands) num_bands = lc::kMaxBands;
  if (num_bands < 0) num_bands = 0;
  audio.numBands = static_cast<uint8_t>(num_bands);
  for (int b = 0; b < num_bands; b++) {
    audio.left[b] = left[b];
    audio.right[b] = right[b];
    audio.vocal[b] = vocal ? vocal[b] : 0.0f;
  }
  audio.agcRefDb = agc_ref_db;
  show.pushAudio(audio, dt_s);
}

// One LED frame from the latest audio into out_rgb (3 bytes per LED). Returns the LED count.
LC_API int lc_render_frame(double time_s, float dt_s, float brightness, unsigned char* out_rgb) {
  show.render(time_s, dt_s, brightness, out_rgb);
  return static_cast<int>(show.layout().size());
}

// Lock-step: one audio frame and one LED frame together. Returns the LED count.
LC_API int lc_render(double time_s, float dt_s, const float* left, const float* right, int num_bands,
                     float agc_ref_db, float brightness, unsigned char* out_rgb) {
  lc_push_audio(dt_s, left, right, nullptr, num_bands, agc_ref_db);
  return lc_render_frame(time_s, dt_s, brightness, out_rgb);
}

// Manual strobe overlay (see lc::Show). Rate is clamped to Show's safety limits.
LC_API void lc_set_strobe(int on) { show.setStrobe(on != 0); }
LC_API float lc_set_strobe_bpm(float bpm) {
  show.setStrobeBpm(bpm);
  return show.strobeBpm();
}

// out: on (0/1), bpm, flashing-right-now (0/1), min bpm, max bpm.
LC_API int lc_strobe(float* out, int capacity) {
  if (capacity < 5) return -1;
  out[0] = show.strobe() ? 1.0f : 0.0f;
  out[1] = show.strobeBpm();
  out[2] = show.strobeFlashing() ? 1.0f : 0.0f;
  out[3] = lc::Show::kMinStrobeBpm;
  out[4] = lc::Show::kMaxStrobeBpm;
  return 5;
}

// Palettes (lc/Palette.h): count, names, and each one's 16 linear-light colours (48 floats).
LC_API int lc_palette_count(void) { return lc::paletteCount(); }
LC_API const char* lc_palette_name(int i) { return i >= 0 && i < lc::paletteCount() ? lc::paletteName(i) : ""; }
LC_API int lc_palette_colors(int i, float* out, int capacity) {
  if (i < 0 || i >= lc::paletteCount() || capacity < 3 * lc::kPaletteSize) return -1;
  const lc::Palette& pal = lc::paletteAt(static_cast<uint8_t>(i));
  for (int k = 0; k < lc::kPaletteSize; k++) {
    out[3 * k] = pal.colors[k].r;
    out[3 * k + 1] = pal.colors[k].g;
    out[3 * k + 2] = pal.colors[k].b;
  }
  return lc::kPaletteSize;
}

// The run-time palette (the firmware's `custompalette`): name and 2-6 sRGB 0xRRGGBB stops.
LC_API int lc_set_custom_palette(const char* name, const unsigned int* rgb, int count) {
  if (count < 2 || count > lc::kMaxCustomStops) return 0;
  uint32_t stops[lc::kMaxCustomStops];
  for (int j = 0; j < count; j++) stops[j] = rgb[j];
  if (!lc::setCustomPalette(name, stops, static_cast<uint8_t>(count))) return 0;
  show.customPaletteChanged();
  return 1;
}

// Global colour (see lc::Show): palette choice, mode, cycle time.
LC_API void lc_set_palette(int i) {
  if (i >= 0 && i < lc::paletteCount()) show.setPalette(static_cast<uint8_t>(i));
}
LC_API void lc_set_color_mode(int mode) {
  if (mode >= 0 && mode < lc::Show::kColorModeCount) show.setColorMode(static_cast<uint8_t>(mode));
}
LC_API float lc_set_color_cycle_s(float seconds) {
  show.setColorCycleS(seconds);
  return show.colorCycleS();
}

// Manual trigger (pad B8): down 1 with a velocity 0-1, then down 0.
LC_API void lc_set_trigger(int down, float velocity) { show.setTrigger(down != 0, velocity); }

// out: global palette, active palette, colour mode, cycle seconds, trigger held (0/1).
LC_API int lc_color(float* out, int capacity) {
  if (capacity < 5) return -1;
  out[0] = show.palette();
  out[1] = show.activePalette();
  out[2] = show.colorMode();
  out[3] = show.colorCycleS();
  out[4] = show.triggerHeld() ? 1.0f : 0.0f;
  return 5;
}

// Audio analyzer tuning (lc::AnalyzerTuning), by index: name, value and range.
LC_API int lc_analyzer_param_count(void) { return lc::AnalyzerTuning::kCount; }
LC_API int lc_analyzer_param_info(int i, const char** name, float* value, float* minValue, float* maxValue) {
  if (i < 0 || i >= lc::AnalyzerTuning::kCount) return -1;
  const uint8_t k = static_cast<uint8_t>(i);
  *name = lc::AnalyzerTuning::name(k);
  *value = show.analyzerTuning().get(k);
  *minValue = lc::AnalyzerTuning::minValue(k);
  *maxValue = lc::AnalyzerTuning::maxValue(k);
  return 0;
}
// Returns the value applied (clamped).
LC_API float lc_set_analyzer_param(int i, float value) {
  if (i < 0 || i >= lc::AnalyzerTuning::kCount) return 0;
  show.analyzerTuning().set(static_cast<uint8_t>(i), value);
  return show.analyzerTuning().get(static_cast<uint8_t>(i));
}

// Writes the features from the last render (LC_F_COUNT values, bools as 0/1). Returns the count.
LC_API int lc_features(float* out, int capacity) {
  if (capacity < LC_F_COUNT) return -1;
  const lc::AudioFeatures& f = show.features();
  out[LC_F_LEVEL] = f.level;
  out[LC_F_BASS] = f.bass;
  out[LC_F_MID] = f.mid;
  out[LC_F_TREBLE] = f.treble;
  out[LC_F_BASS_RISE] = f.bassRise;
  out[LC_F_MID_RISE] = f.midRise;
  out[LC_F_TREBLE_RISE] = f.trebleRise;
  out[LC_F_TOTAL_FLUX] = f.totalFlux;
  out[LC_F_ONSET] = f.onset ? 1.0f : 0.0f;
  out[LC_F_ONSET_STRENGTH] = f.onsetStrength;
  out[LC_F_SINCE_ONSET] = f.secondsSinceOnset;
  out[LC_F_BASS_HIT] = f.bassHit ? 1.0f : 0.0f;
  out[LC_F_SINCE_BASS_HIT] = f.secondsSinceBassHit;
  out[LC_F_KICK_PROB] = f.kickProb;
  out[LC_F_SNARE_PROB] = f.snareProb;
  out[LC_F_HAT_PROB] = f.hatProb;
  out[LC_F_KICK_HIT] = f.kickHit ? 1.0f : 0.0f;
  out[LC_F_SNARE_HIT] = f.snareHit ? 1.0f : 0.0f;
  out[LC_F_HAT_HIT] = f.hatHit ? 1.0f : 0.0f;
  out[LC_F_SINCE_KICK_HIT] = f.secondsSinceKickHit;
  out[LC_F_SINCE_SNARE_HIT] = f.secondsSinceSnareHit;
  out[LC_F_SINCE_HAT_HIT] = f.secondsSinceHatHit;
  return LC_F_COUNT;
}

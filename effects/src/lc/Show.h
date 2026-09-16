#pragma once

#include <vector>

#include "AudioFeatures.h"
#include "Effect.h"
#include "Layout.h"

namespace lc {

// Runs the selected effect on one layout: owns the audio analyzer and the colour
// buffer. The simulator's DLL and the Teensy LED firmware both drive effects through
// this class, so they behave identically.
class Show {
 public:
  // Returns false for an invalid config (see Layout::buildGrid).
  bool setGrid(const GridConfig& config);
  const Layout& layout() const { return layout_; }

  bool selectEffect(uint8_t index);
  uint8_t effectIndex() const { return effectIndex_; }
  Effect* effect();

  // Renders one frame into bytes (3 per LED, RGB order).
  void render(const AudioFrame& audio, double timeS, float dtS, float brightness, uint8_t* bytes);
  const AudioFeatures& features() const { return analyzer_.features(); }

  // Manual strobe: an overlay on whatever effect is playing (control panel pad A5 / knob K1).
  // While on, the whole ceiling flashes white for kStrobeDuty of each beat and the effect is
  // dimmed to kStrobeBetween in between. Timing comes from the frame's timeS, so it looks the
  // same at any frame rate.
  //
  // SAFETY: flashing light can trigger photosensitive reactions. The rate is clamped to
  // kMinStrobeBpm..kMaxStrobeBpm (300 BPM = 5 Hz, already above the usual 3 Hz guidance), and it
  // is a held control on the panel, never automatic.
  static constexpr float kMinStrobeBpm = 40.0f;
  static constexpr float kMaxStrobeBpm = 300.0f;
  static constexpr float kDefaultStrobeBpm = 128.0f;  // matches the control panel's catalog
  static constexpr float kStrobeDuty = 0.15f;     // fraction of each beat that is lit
  static constexpr float kStrobeBetween = 0.2f;   // how much of the effect shows between flashes

  void setStrobe(bool on) { strobe_ = on; }
  void setStrobeBpm(float bpm) { strobeBpm_ = clampf(bpm, kMinStrobeBpm, kMaxStrobeBpm); }
  bool strobe() const { return strobe_; }
  float strobeBpm() const { return strobeBpm_; }
  // True if the last rendered frame fell inside a flash.
  bool strobeFlashing() const { return flashing_; }

 private:
  Layout layout_;
  AudioAnalyzer analyzer_;
  std::vector<Rgb> colors_;
  RenderContext ctx_;
  uint8_t effectIndex_ = 0;
  bool strobe_ = false;
  bool flashing_ = false;
  float strobeBpm_ = kDefaultStrobeBpm;
};

}  // namespace lc

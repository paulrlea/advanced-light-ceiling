#pragma once

#include <vector>

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// The drum detectors made visible, each drum in its own place with its own motion: kicks glow
// over the middle strips and spread as they fade, snares crack across every strip as a bar that
// splits and races out to both ends, and hats tick short flecks near the ends. Silent music, dark
// ceiling. The pad plays a snare by hand; hold it for a roll that speeds up.
class DrumKit : public Effect {
 public:
  DrumKit();
  const char* name() const override { return "Drum kit"; }
  const char* description() const override {
    return "Kicks glow in the middle, snares crack out to the ends, hats tick near them. Pad plays a fill.";
  }
  const char* triggerLabel() const override { return "Fill"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kLevel, kKickWidth, kFade, kSnareSpeed, kHatSize, kHatZone, kColorSpread,
         kKicks, kSnares, kHats, kCount };
  Param params_[kCount];

  struct Crack {
    float age;       // seconds
    float strength;  // 0-1
    bool active;
  };
  struct Tick {
    float age;
    float strength;
    float cell;  // centre, cells along the strip
    uint16_t strip;
    bool active;
  };
  static constexpr int kMaxCracks = 8;
  static constexpr int kMaxTicks = 32;
  Crack cracks_[kMaxCracks];
  Tick ticks_[kMaxTicks];

  StripGrid grid_;
  static constexpr uint32_t kSeed = 0xD2C0517Eu;
  Rng rng_{kSeed};
  std::vector<float> along_;  // per cell: kick brightness along the strip, brightest mid-strip
  float kick_ = 0;            // kick envelope, 0-1
  float kickSpread_ = 0;      // 0 on the hit, toward 1 as it fades
  bool hatFar_ = false;       // which end the next hat lands at
  float heldS_ = 0;           // how long the pad has been held
  float rollDebt_ = 0;        // fraction of the next roll stroke

  void crack(float strength);
  void tick(float strength);
};

}  // namespace lc

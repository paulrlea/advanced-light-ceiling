#pragma once

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// Drops streak down the strips with fading tails. Treble sets how many fall, hits throw in a
// few more, and a light drizzle keeps going when the music stops. Hold the pad for a downpour.
class Rain : public Effect {
 public:
  Rain();
  const char* name() const override { return "Rain"; }
  const char* description() const override {
    return "Drops streak along the strips; treble and hits bring more. Hold the pad for a downpour.";
  }
  const char* triggerLabel() const override { return "Downpour"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kRate, kCalmRate, kBurst, kSpeed, kTail, kColorSpread, kReverse, kCount };
  Param params_[kCount];

  struct Drop {
    float head;    // cells along the strip
    float speed;   // cells per second
    float tail;    // cells
    float brightness;
    float color;   // palette position
    uint16_t strip;
    bool active;
  };
  static constexpr int kMaxDrops = 160;
  Drop drops_[kMaxDrops];

  StripGrid grid_;
  static constexpr uint32_t kSeed = 0x5EED0001u;
  Rng rng_{kSeed};
  float pending_ = 0;
  float downpour_ = 0;  // 0-1, eases in and out with the pad

  void spawn(float strength, float speedScale);
};

}  // namespace lc

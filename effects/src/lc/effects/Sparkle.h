#pragma once

#include "../Effect.h"

namespace lc {

// Short twinkles at random LEDs. Treble energy keeps a steady stream of them coming,
// onsets throw in a burst, and each one fades out over fade_s. The pad throws a burst by hand,
// and holding it keeps a shower going.
class Sparkle : public Effect {
 public:
  Sparkle();
  const char* name() const override { return "Sparkle"; }
  const char* description() const override {
    return "Random twinkles across the ceiling; treble and hits spawn more, each fades out.";
  }
  const char* triggerLabel() const override { return "Burst"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  // Parameter indices; the order must match the params_ initializer in Sparkle.cpp.
  enum { kRate, kBurst, kFade, kSize, kColorSpread, kPaleness, kCount };
  Param params_[kCount];

  struct Spark {
    float x, y;
    double born;
    float strength, color;  // color: palette position
    bool active;
  };
  static constexpr int kMaxSparks = 96;
  Spark sparks_[kMaxSparks];

  float pending_ = 0;  // fractional sparkles owed by the treble stream
  uint32_t rng_ = 0x2545F491u;

  float random01();
  void spawn(const Layout& layout, double now, float strength);
};

}  // namespace lc

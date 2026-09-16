#pragma once

#include <vector>

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// A disco floor on the ceiling: the surface is split into tiles, and each kick lights a few
// random ones in palette colours that fade out. Tap the pad to light tiles by hand.
class BeatTiles : public Effect {
 public:
  BeatTiles();
  const char* name() const override { return "Beat tiles"; }
  const char* description() const override {
    return "Disco-floor tiles: each kick lights a few random tiles that fade. Tap the pad to add one.";
  }
  const char* triggerLabel() const override { return "Tile"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kAcross, kAlong, kPerKick, kFade, kOnsetTiles, kColorStep, kGaps, kCount };
  Param params_[kCount];

  static constexpr int kMaxTiles = 16 * 16;
  struct Tile {
    float level;  // 0-1, fades out
    float color;  // palette position
  };
  Tile tiles_[kMaxTiles];

  StripGrid grid_;
  std::vector<int16_t> tileOf_;  // per LED: tile index, or -1 for a gap
  uint8_t builtAcross_ = 0, builtAlong_ = 0;
  bool builtGaps_ = false;
  static constexpr uint32_t kSeed = 0x7115EED1u;
  Rng rng_{kSeed};
  float color_ = 0;        // palette position that steps on each kick
  int16_t lastLit_[8];     // tiles lit on the previous kick, to avoid repeats

  void assignTiles(const Layout& layout);
  void light(int count, float level);
};

}  // namespace lc

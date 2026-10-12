#pragma once

#include <vector>

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// A thunderstorm. Snares (and claps) strike forked bolts: a leader races along a strip, jogging
// to the next strip now and then and throwing branches, then the channel flashes, re-strikes once
// or twice and leaves an afterglow. Dim clouds drift behind; kicks rumble them and each bolt lights
// the clouds around it. With no music a quiet storm keeps going. Hold the pad for a storm.
class Lightning : public Effect {
 public:
  Lightning();
  const char* name() const override { return "Lightning"; }
  const char* description() const override {
    return "Snares strike forked bolts through rumbling clouds. Hold the pad for a storm.";
  }
  const char* triggerLabel() const override { return "Storm"; }
  int8_t signaturePalette() const override { return kPaletteIce; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kLevel, kCloud, kRumble, kBranches, kReach, kFade, kCalm, kCount };
  Param params_[kCount];

  // A straight run of a bolt along one strip, from cell c0 to c1 (either direction).
  struct Segment {
    float d0;      // distance along the bolt's path at c0, cells (for the leader)
    float weight;  // 1 = main channel, less for branches
    int16_t c0, c1;
    uint8_t strip;
  };
  static constexpr int kMaxSegments = 16;
  struct Bolt {
    Segment seg[kMaxSegments];
    float age;        // seconds
    float pathLen;    // cells, longest path the leader travels
    float strength;   // 0-1
    float restrike1, restrike2;  // seconds after the main flash
    float centre;     // strip the bolt mostly sits on, for lighting the clouds
    uint8_t count;
    bool active;
  };
  static constexpr int kMaxBolts = 4;
  Bolt bolts_[kMaxBolts];

  static constexpr uint16_t kKnot = 6;  // cloud noise is evaluated every kKnot cells
  StripGrid grid_;
  static constexpr uint32_t kSeed = 0x7B0177EDu;
  Rng rng_{kSeed};
  std::vector<float> knots_;   // per strip, per knot: cloud density 0-1
  std::vector<float> stripLight_;  // per strip this frame: light from bolts
  double z_ = 0;               // cloud drift
  float rumble_ = 0;           // kick envelope
  float storm_ = 0;            // pad envelope, 0-1
  float calmDebt_ = 0;         // fraction of the next unprompted bolt
  float sinceStrike_ = 1;      // seconds since the last bolt

  void strike(float strength);
  float flash(const Bolt& b, float leaderTime, bool afterglow) const;
};

}  // namespace lc

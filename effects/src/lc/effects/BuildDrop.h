#pragma once

#include <vector>

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// For the big moment in a track. Between moments: a calm wash that follows the bass. Build-up:
// light closes in from the edges and the sparkle speeds up. Drop: one burst over the whole
// ceiling, then blocks and shockwaves slam on every kick for a while.
//
// Hold the pad through the build-up and let go on the drop. With auto_drop on it also watches the
// music: a stretch with the bass pulled out starts a build, and the bass coming back drops it.
class BuildDrop : public Effect {
 public:
  BuildDrop();
  const char* name() const override { return "Build & drop"; }
  const char* description() const override {
    return "Hold the pad to build (light closes in), release to drop (burst, then blocks on kicks).";
  }
  const char* triggerLabel() const override { return "Drop"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kBuildS, kDropS, kBurst, kSparkle, kIdleLevel, kSensitivity, kAutoDrop, kCount };
  Param params_[kCount];
  enum State { kIdle, kBuild, kDrop };

  static constexpr int kSparks = 64;
  struct Spark {
    uint32_t led;
    float level;
  };
  Spark sparks_[kSparks];

  static constexpr int kTilesAcross = 4, kTilesAlong = 4;
  float tiles_[kTilesAcross * kTilesAlong];
  float tileColor_[kTilesAcross * kTilesAlong];

  StripGrid grid_;
  std::vector<float> edge_;    // per LED: 0 centre - 1 edge (rectangular)
  std::vector<uint8_t> tile_;  // per LED: tile index
  static constexpr uint32_t kSeed = 0xB01D0001u;
  Rng rng_{kSeed};

  State state_ = kIdle;
  bool autoBuild_ = false;     // the current build was started by the music, not the pad
  float progress_ = 0;         // build-up 0-1
  float stateS_ = 0;           // seconds in the current state
  float burst_ = 0;
  float wash_ = 0;
  float sparkDebt_ = 0;
  float color_ = 0;            // palette position that steps on each kick during the drop
  double waveBorn_ = -1e9;
  float bassSlow_ = 0, bassLong_ = 0;
  float quietS_ = 0;           // how long the bass has been pulled out

  void enter(State s);
  void spark(float level);
};

}  // namespace lc

#pragma once

#include <vector>

#include "../Effect.h"

namespace lc {

// TEMPLATE EFFECT: copy Pulse.h / Pulse.cpp to start a new effect (see EFFECTS_GUIDE.md).
//
// The whole ceiling breathes with the music's loudness and flashes on onsets. Colour comes from
// the palette and moves along it when treble outweighs bass; the edges can fade out. The pad
// (a manual trigger, see triggerLabel) fires a flash by hand.
class Pulse : public Effect {
 public:
  Pulse();
  const char* name() const override { return "Pulse"; }
  const char* description() const override {
    return "Whole ceiling breathes with loudness and flashes on hits; colour follows bass vs treble.";
  }
  const char* triggerLabel() const override { return "Flash"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  // Parameter indices; the order must match the params_ initializer in Pulse.cpp.
  enum { kBase, kFlash, kFlashDecay, kPosition, kSwing, kEdgeFade, kCount };
  Param params_[kCount];

  // Per-LED data computed once in begin(), not every frame.
  std::vector<float> edgeDistance_;  // 0 at the layout centre, 1 at the farthest LED

  float flash_ = 0;  // current flash brightness, decays between onsets
};

}  // namespace lc

#pragma once

#include "AudioFeatures.h"
#include "Layout.h"
#include "Palette.h"
#include "Types.h"

namespace lc {

// Base class for effects. Subclasses own a Param array and pass it up in their
// constructor, then read values with p(index) while rendering.
class Effect {
 public:
  Effect(Param* params, uint8_t paramCount) : params_(params), paramCount_(paramCount) {}
  virtual ~Effect() {}

  virtual const char* name() const = 0;
  virtual const char* description() const = 0;

  // A palette this effect is designed around (e.g. kPaletteLava), or kNoPalette to follow the
  // global colours. lc::Show decides when it applies (see Show::ColorMode).
  virtual int8_t signaturePalette() const { return kNoPalette; }

  // Short label for the manual trigger pad (e.g. "Drop"), or nullptr if the effect has none.
  // Effects with a trigger read ctx.triggerPressed / triggerReleased / triggerHeld.
  virtual const char* triggerLabel() const { return nullptr; }

  // True for effects meant to keep glowing with no music (ambient looks, house lights).
  // Only changes what sim/effect_check.py expects in silence.
  virtual bool playsInSilence() const { return false; }

  // Called when the effect is selected or the layout changes. Reset state and
  // precompute per-LED data here.
  virtual void begin(const Layout& layout) { (void)layout; }

  // Fill out[0 .. layout.size()) with linear-light colors. See effects/EFFECTS_GUIDE.md.
  virtual void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                      const RenderContext& ctx, Rgb* out) = 0;

  uint8_t paramCount() const { return paramCount_; }
  const Param& param(uint8_t i) const { return params_[i]; }
  int findParam(const char* name) const;
  // Clamps to the parameter's range and snaps to its step.
  void setParam(uint8_t i, float value);
  void resetParams();

 protected:
  float p(uint8_t i) const { return params_[i].value; }
  bool on(uint8_t i) const { return params_[i].value >= 0.5f; }

 private:
  Param* params_;
  uint8_t paramCount_;
};

}  // namespace lc

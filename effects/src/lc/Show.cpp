#include "Show.h"

#include "Effects.h"

namespace lc {

bool Show::setGrid(const GridConfig& config) {
  if (!layout_.buildGrid(config)) {
    colors_.clear();
    return false;
  }
  colors_.assign(layout_.size(), Rgb{0, 0, 0});
  if (Effect* e = effect()) e->begin(layout_);
  return true;
}

Effect* Show::effect() { return effectAt(effectIndex_); }

bool Show::selectEffect(uint8_t index) {
  Effect* e = effectAt(index);
  if (!e) return false;
  effectIndex_ = index;
  e->begin(layout_);
  return true;
}

void Show::render(const AudioFrame& audio, double timeS, float dtS, float brightness, uint8_t* bytes) {
  if (layout_.size() == 0) return;
  const AudioFeatures& features = analyzer_.update(audio, dtS);
  ctx_.timeS = timeS;
  ctx_.dtS = dtS;
  ctx_.frame++;
  effect()->render(layout_, audio, features, ctx_, colors_.data());

  flashing_ = false;
  if (strobe_) {
    // Phase within the current beat, from absolute time so the rate is frame-rate independent.
    const double beats = timeS * (strobeBpm_ / 60.0);
    flashing_ = (beats - std::floor(beats)) < kStrobeDuty;
    for (Rgb& c : colors_) {
      if (flashing_)
        c = Rgb{1.0f, 1.0f, 1.0f};
      else
        c = c * kStrobeBetween;
    }
  }

  toBytes(colors_.data(), colors_.size(), brightness, bytes);
}

}  // namespace lc

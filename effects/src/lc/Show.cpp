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

void Show::pushAudio(const AudioFrame& audio, float dtS) {
  audio_ = audio;
  const AudioFeatures& f = analyzer_.update(audio, dtS);
  if (f.onset) {
    pendingOnset_ = true;
    pendingOnsetStrength_ = maxf(pendingOnsetStrength_, f.onsetStrength);
  }
  if (f.bassHit) pendingBassHit_ = true;
  audioFresh_ = true;
  audioAgeS_ = 0;
}

void Show::render(double timeS, float dtS, float brightness, uint8_t* bytes) {
  if (layout_.size() == 0) return;
  if (!audioFresh_) audioAgeS_ += dtS;

  // Hold the latest audio features; deliver one-shot events once, and keep the "seconds since"
  // counters moving at the LED rate rather than in audio-frame steps.
  frameFeatures_ = analyzer_.features();
  frameFeatures_.onset = pendingOnset_;
  frameFeatures_.onsetStrength = pendingOnset_ ? pendingOnsetStrength_ : 0.0f;
  frameFeatures_.bassHit = pendingBassHit_;
  frameFeatures_.secondsSinceOnset += audioAgeS_;
  frameFeatures_.secondsSinceBassHit += audioAgeS_;

  ctx_.timeS = timeS;
  ctx_.dtS = dtS;
  ctx_.frame++;
  ctx_.audioFresh = audioFresh_;
  ctx_.audioAgeS = audioAgeS_;
  effect()->render(layout_, audio_, frameFeatures_, ctx_, colors_.data());
  pendingOnset_ = pendingBassHit_ = audioFresh_ = false;
  pendingOnsetStrength_ = 0;

  if (!strobe_) {
    flashing_ = false;
    strobeBeat_ = -1;
  } else {
    // Phase within the current beat, from absolute time so the rate is frame-rate independent.
    const double beats = timeS * (strobeBpm_ / 60.0);
    const int64_t beat = static_cast<int64_t>(std::floor(beats));
    const bool inFlash = (beats - std::floor(beats)) < kStrobeDuty;
    const bool newBeat = beat != strobeBeat_;
    // After a dark frame, light up if we're in a flash or a beat started since (its flash may
    // have fallen between frames). After a lit frame, stay lit only within the same flash.
    flashing_ = flashing_ ? (inFlash && !newBeat) : (inFlash || newBeat);
    strobeBeat_ = beat;
    const Rgb level = flashing_ ? Rgb{1.0f, 1.0f, 1.0f} : Rgb{0.0f, 0.0f, 0.0f};  // no effect in between
    for (Rgb& c : colors_) c = level;
  }

  toBytes(colors_.data(), colors_.size(), brightness, bytes);
}

}  // namespace lc

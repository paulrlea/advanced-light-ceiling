#include "Show.h"

#include "Effects.h"

namespace lc {

Rgb Show::sampleColor(float xCm, float yCm) const {
  // Four nearest physical LEDs, independent of strip wiring order. Read the
  // rendered linear colors before master brightness, not the palette swatch.
  float distance[4] = {1e30f, 1e30f, 1e30f, 1e30f};
  size_t nearest[4] = {};
  for (size_t i = 0; i < layout_.size(); ++i) {
    const float dx = layout_[i].x - xCm, dy = layout_[i].y - yCm;
    const float d = dx*dx + dy*dy;
    for (int j = 0; j < 4; ++j) {
      if (d < distance[j]) {
        for (int k = 3; k > j; --k) { distance[k] = distance[k-1]; nearest[k] = nearest[k-1]; }
        distance[j] = d; nearest[j] = i;
        break;
      }
    }
  }
  Rgb result{0, 0, 0};
  float total = 0;
  for (int j = 0; j < 4 && distance[j] < 1e30f; ++j) {
    const float weight = 1.0f / (1.0f + distance[j]);
    result += colors_[nearest[j]] * weight;
    total += weight;
  }
  if (total > 0) result = result * (1.0f / total);
  return {clamp01(result.r), clamp01(result.g), clamp01(result.b)};
}

bool Show::setGrid(const GridConfig& config) {
  if (!layout_.buildGrid(config)) {
    colors_.clear();
    return false;
  }
  colors_.assign(layout_.size(), Rgb{0, 0, 0});
  if (!colorStarted_) applyColorForEffect();
  if (Effect* e = effect()) e->begin(layout_);
  return true;
}

Effect* Show::effect() { return effectAt(effectIndex_); }

bool Show::selectEffect(uint8_t index) {
  Effect* e = effectAt(index);
  if (!e) return false;
  // Re-selecting the running effect (a reload, a resent state) leaves the colours alone.
  const bool changed = index != effectIndex_ || !colorStarted_;
  effectIndex_ = index;
  if (changed) applyColorForEffect();
  e->begin(layout_);
  return true;
}

float Show::random01() {
  // xorshift32: deterministic and identical on every platform
  rng_ ^= rng_ << 13;
  rng_ ^= rng_ >> 17;
  rng_ ^= rng_ << 5;
  return (rng_ >> 8) / 16777216.0f;
}

void Show::showPalette(uint8_t index) {
  if (index >= kPaletteCount) index = kDefaultPalette;
  if (!colorStarted_) {
    blended_ = paletteAt(index);
    fadeT_ = 1.0f;
  } else if (index != activePalette_) {
    fadeFrom_ = blended_;  // fade from what is on the ceiling, even if that is mid-fade
    fadeT_ = 0.0f;
  }
  activePalette_ = index;
  colorStarted_ = true;
}

void Show::applyColorForEffect() {
  Effect* e = effect();
  const int8_t signature = e ? e->signaturePalette() : kNoPalette;
  uint8_t next = globalPalette_;
  if (colorMode_ == kColorDefaults) {
    // Every effect starts in its own colours: its signature palette, or the default. A palette
    // picked by hand only lasts until the next effect change. The global palette follows what is
    // showing, so a panel's key strip lights the palette that is actually on the ceiling.
    next = signature >= 0 && signature < kPaletteCount ? static_cast<uint8_t>(signature) : kDefaultPalette;
    globalPalette_ = next;
  } else if (colorMode_ == kColorRandom && colorStarted_) {
    // A multi-colour palette other than the one showing.
    const bool showingMulti = activePalette_ < kMultiPaletteCount;
    uint8_t pick = static_cast<uint8_t>(random01() * (showingMulti ? kMultiPaletteCount - 1 : kMultiPaletteCount));
    if (showingMulti && pick >= activePalette_) pick++;
    if (pick >= kMultiPaletteCount) pick = kMultiPaletteCount - 1;
    globalPalette_ = next = pick;
  }
  showPalette(next);
}

void Show::setPalette(uint8_t index) {
  if (index >= kPaletteCount) return;
  globalPalette_ = index;
  cycleElapsedS_ = 0;
  showPalette(index);
}

void Show::customPaletteChanged() {
  if (colorStarted_ && activePalette_ == kPaletteCustom) {
    fadeFrom_ = blended_;
    fadeT_ = 0.0f;
  }
}

void Show::setTrigger(bool down, float velocity) {
  if (down) {
    pendingPress_ = true;
    triggerVelocity_ = clamp01(velocity);
  } else if (triggerHeld_) {
    pendingRelease_ = true;
  }
  triggerHeld_ = down;
}

void Show::pushAudio(const AudioFrame& audio, float dtS) {
  audio_ = audio;
  const AudioFeatures& f = analyzer_.update(audio, dtS);
  ++audioSequence_;
  if (f.bassHit) ++bassHitCount_;
  if (f.onset) {
    pendingOnset_ = true;
    pendingOnsetStrength_ = maxf(pendingOnsetStrength_, f.onsetStrength);
  }
  if (f.bassHit) pendingBassHit_ = true;
  if (f.kickHit) pendingKickHit_ = true;
  if (f.snareHit) pendingSnareHit_ = true;
  if (f.hatHit) pendingHatHit_ = true;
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
  frameFeatures_.kickHit = pendingKickHit_;
  frameFeatures_.snareHit = pendingSnareHit_;
  frameFeatures_.hatHit = pendingHatHit_;
  frameFeatures_.secondsSinceOnset += audioAgeS_;
  frameFeatures_.secondsSinceBassHit += audioAgeS_;
  frameFeatures_.secondsSinceKickHit += audioAgeS_;
  frameFeatures_.secondsSinceSnareHit += audioAgeS_;
  frameFeatures_.secondsSinceHatHit += audioAgeS_;

  if (colorMode_ == kColorCycle) {
    cycleElapsedS_ += dtS;
    if (cycleElapsedS_ >= cycleS_) {
      cycleElapsedS_ = 0;
      globalPalette_ = globalPalette_ + 1 < kMultiPaletteCount ? globalPalette_ + 1 : 0;
      showPalette(globalPalette_);
    }
  }
  if (fadeT_ < 1.0f) {
    fadeT_ = clamp01(fadeT_ + dtS / kPaletteFadeS);
    // Smoothstep, so the blend neither starts nor stops abruptly.
    blendPalettes(fadeFrom_, paletteAt(activePalette_), fadeT_ * fadeT_ * (3.0f - 2.0f * fadeT_), blended_);
  } else {
    blended_ = paletteAt(activePalette_);
  }

  ctx_.timeS = timeS;
  ctx_.dtS = dtS;
  ctx_.frame++;
  ctx_.audioFresh = audioFresh_;
  ctx_.audioAgeS = audioAgeS_;
  ctx_.palette = &blended_;
  ctx_.triggerPressed = pendingPress_;
  ctx_.triggerReleased = pendingRelease_;
  ctx_.triggerHeld = triggerHeld_;
  ctx_.triggerVelocity = triggerVelocity_;
  effect()->render(layout_, audio_, frameFeatures_, ctx_, colors_.data());
  pendingOnset_ = pendingBassHit_ = pendingKickHit_ = pendingSnareHit_ = pendingHatHit_ = audioFresh_ = false;
  pendingOnsetStrength_ = 0;
  pendingPress_ = pendingRelease_ = false;

  if (!strobe_) {
    flashing_ = false;
    strobeBeat_ = -1;
  } else {
    // Phase counted from the press (so the room's DMX strobe, which also starts at the press, flashes
    // with it), in absolute time so the rate is frame-rate independent.
    if (strobeBeat_ < 0) strobeOrigin_ = timeS;
    const double beats = (timeS - strobeOrigin_) * (strobeBpm_ / 60.0);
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

#pragma once

#include <vector>

#include "../BandNormalizer.h"
#include "../Effect.h"

namespace lc {

// Frequency as distance from the centre: low_hz in the middle, high_hz at the edge (log scale). One ring lights
// at whichever band is loudest right now, so a track whose dominant note swings (a bass slide, a
// lead sweeping up) sends the ring flying in and out. The ring's colour follows its frequency and
// its brightness how far the peak stands out above the rest of the spectrum.
//
// Picking the peak: the loudest band wins (with a small margin so near-equal peaks don't
// flicker), and the ring's exact position is interpolated within `window_bands` of it, so it
// slides between bands rather than stepping. `glide_s` smooths its motion in time. Both default
// tight, so swings show.
class FrequencyRings : public Effect {
 public:
  FrequencyRings();
  const char* name() const override { return "Frequency rings"; }
  const char* description() const override {
    return "Bass in the middle, treble at the edge: a ring lights at the loudest frequency and follows it.";
  }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kLevel, kWidth, kWindow, kGlide, kNorm, kTrail, kBackground, kInvert, kOval, kLowHz, kHighHz, kVocals, kCount };
  bool usedVocals_ = false;  // the input the normalizer has been learning
  Param params_[kCount];

  void buildRadii(const Layout& layout);
  void setBands(uint8_t numBands);
  float bandAtLog(float logHz) const;
  float logAtBand(float band) const;
  float logCentre_[kMaxBands] = {};  // per band: log of its centre frequency (Hz)
  float builtOval_ = -1;  // oval the radii were built for

  BandNormalizer normalizer_;
  std::vector<float> radius_;  // per LED: oval distance from the centre, 0 centre - 1 farthest LED
  std::vector<Rgb> trail_;     // per LED: fading afterimage
  float maxRadiusCm_ = 1;
  float pos_ = 0;         // smoothed ring position, 0 lowest band - 1 highest
  float lastRingR_ = -1;  // ring radius on the previous LED frame (-1 = none yet)
  float bright_ = 0;      // smoothed ring brightness
  float target_ = 0;      // where the peak is this audio frame
  float targetBright_ = 0;
  float levels_[kMaxBands] = {};  // normalized mono band levels this audio frame
  uint8_t numBands_ = 0;
  uint8_t held_ = 0xFF;  // band the ring is following (0xFF = none yet)
};

}  // namespace lc

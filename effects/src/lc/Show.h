#pragma once

#include <cstdint>
#include <vector>

#include "AudioFeatures.h"
#include "Effect.h"
#include "Layout.h"

namespace lc {

// Runs the selected effect on one layout: owns the audio analyzer and the colour
// buffer. The simulator's DLL and the Teensy LED firmware both drive effects through
// this class, so they behave identically.
class Show {
 public:
  // Returns false for an invalid config (see Layout::buildGrid).
  bool setGrid(const GridConfig& config);
  const Layout& layout() const { return layout_; }

  bool selectEffect(uint8_t index);
  uint8_t effectIndex() const { return effectIndex_; }
  Effect* effect();

  // Two clocks. Audio frames and LED frames arrive independently:
  //  - pushAudio() for every analysis frame (86/s from the Visualizer), with the audio frame's dt.
  //    The analyzer runs here, so onset detection doesn't depend on the LED frame rate.
  //  - render() for every LED frame, as fast as the data outputs allow. The effect gets the latest
  //    audio; one-shot events (onset, bassHit) are delivered on exactly one LED frame, even if
  //    several audio frames arrived in between (strongest onset wins) or none did.
  void pushAudio(const AudioFrame& audio, float dtS);
  // Renders one LED frame into bytes (3 per LED, RGB order).
  void render(double timeS, float dtS, float brightness, uint8_t* bytes);
  // Lock-step: one audio frame per LED frame (the old single-clock behaviour).
  void render(const AudioFrame& audio, double timeS, float dtS, float brightness, uint8_t* bytes) {
    pushAudio(audio, dtS);
    render(timeS, dtS, brightness, bytes);
  }
  // The features the effect saw on the last render().
  const AudioFeatures& features() const { return frameFeatures_; }
  // Monotonic audio counters retain short hits between slower DMX polls.
  uint32_t audioSequence() const { return audioSequence_; }
  uint32_t bassHitCount() const { return bassHitCount_; }
  float bassHitAge() const { return analyzer_.features().secondsSinceBassHit + audioAgeS_; }
  Rgb cueColor() const { return blended_.sample(0.5f); }
  Rgb sampleColor(float xCm, float yCm) const;
  // Detection constants of the shared analyzer (see AnalyzerTuning).
  AnalyzerTuning& analyzerTuning() { return analyzer_.tuning(); }

  // Manual strobe: an overlay on whatever effect is playing (control panel pad A5 / knob K1).
  // While on, the whole ceiling is pure black and white: white for kStrobeDuty of each beat and
  // off in between, with none of the effect showing through. Timing comes from the frame's timeS, so it looks the
  // same at any frame rate. Above ~300 BPM a flash is shorter than a frame, so every beat that
  // starts between two frames still gets one lit frame, and a lit frame is always followed by a
  // dark one (the fastest visible strobe is half the frame rate: 43 Hz on the Teensy).
  //
  // SAFETY: flashing light can trigger photosensitive seizures, most often at 3-30 Hz. The top
  // rate (1000 BPM = 16.7 Hz) is squarely in that range, by choice, for build-ups. It stays a held
  // control on the panel, never automatic; lowering kMaxStrobeBpm is a one-line change.
  static constexpr float kMinStrobeBpm = 40.0f;
  static constexpr float kMaxStrobeBpm = 1000.0f;
  static constexpr float kDefaultStrobeBpm = 128.0f;  // matches the control panel's catalog
  static constexpr float kStrobeDuty = 0.15f;     // fraction of each beat that is lit

  void setStrobe(bool on) { strobe_ = on; }
  void setStrobeBpm(float bpm) { strobeBpm_ = clampf(bpm, kMinStrobeBpm, kMaxStrobeBpm); }
  bool strobe() const { return strobe_; }
  float strobeBpm() const { return strobeBpm_; }
  // True if the last rendered frame fell inside a flash.
  bool strobeFlashing() const { return flashing_; }

  // Colour. The global palette is the one last chosen (a key on the control panel, or picked by
  // the mode); the active palette is what the effect draws with. Choosing a palette always
  // recolours what is running, signature effects included. The mode decides what happens on the
  // next effect change:
  enum ColorMode : uint8_t {
    kColorDefaults = 0,  // each effect starts in its signature palette, or kDefaultPalette if it has
                         // none; a palette picked by hand lasts until the next effect change
    kColorHold,          // the global palette stays on every effect, signature ones included
    kColorRandom,        // each effect change picks a different multi-colour palette
    kColorCycle,         // the global palette steps to the next multi-colour one every cycle seconds
    kColorModeCount
  };
  static constexpr uint8_t kDefaultPalette = kPaletteRainbow;
  static constexpr float kPaletteFadeS = 0.6f;  // palette changes blend over this long
  static constexpr float kMinCycleS = 5.0f;
  static constexpr float kMaxCycleS = 600.0f;
  static constexpr float kDefaultCycleS = 30.0f;

  void setPalette(uint8_t index);
  // After setCustomPalette: if the custom palette is showing, fade to its new colours.
  void customPaletteChanged();
  uint8_t palette() const { return globalPalette_; }
  uint8_t activePalette() const { return activePalette_; }
  void setColorMode(uint8_t mode) { colorMode_ = mode < kColorModeCount ? mode : static_cast<uint8_t>(kColorDefaults); }
  uint8_t colorMode() const { return colorMode_; }
  void setColorCycleS(float seconds) { cycleS_ = clampf(seconds, kMinCycleS, kMaxCycleS); }
  float colorCycleS() const { return cycleS_; }

  // Manual trigger (control panel pad B8): down with a velocity 0-1, then up. Delivered to the
  // effect on the next LED frame (RenderContext::triggerPressed / triggerReleased / triggerHeld);
  // effects without a triggerLabel() ignore it.
  void setTrigger(bool down, float velocity = 1.0f);
  bool triggerHeld() const { return triggerHeld_; }

 private:
  Layout layout_;
  AudioAnalyzer analyzer_;
  uint32_t audioSequence_ = 0, bassHitCount_ = 0;
  AudioFrame audio_;               // latest audio frame
  AudioFeatures frameFeatures_;    // what the last render() passed to the effect
  bool audioFresh_ = false;
  float audioAgeS_ = 0;
  bool pendingOnset_ = false;      // events from audio frames no render() has delivered yet
  float pendingOnsetStrength_ = 0;
  bool pendingBassHit_ = false;
  bool pendingKickHit_ = false, pendingSnareHit_ = false, pendingHatHit_ = false;
  std::vector<Rgb> colors_;
  RenderContext ctx_;
  uint8_t effectIndex_ = 0;
  bool strobe_ = false;
  bool flashing_ = false;
  int64_t strobeBeat_ = -1;  // beat index of the previous frame, to catch flashes between frames
  float strobeBpm_ = kDefaultStrobeBpm;
  double strobeOrigin_ = 0;  // render time the current strobe started

  void applyColorForEffect();
  void showPalette(uint8_t index);
  float random01();
  uint8_t globalPalette_ = kDefaultPalette;
  uint8_t activePalette_ = kDefaultPalette;
  uint8_t colorMode_ = kColorDefaults;
  bool colorStarted_ = false;  // false until the first palette is shown (no fade in from nothing)
  float cycleS_ = kDefaultCycleS;
  float cycleElapsedS_ = 0;
  Palette fadeFrom_;           // what was showing when the active palette last changed
  Palette blended_;            // what effects see this frame
  float fadeT_ = 1.0f;         // 0-1 progress of the current palette fade
  uint32_t rng_ = 0x9E3779B9u;

  bool triggerHeld_ = false;
  bool pendingPress_ = false;  // trigger edges no render() has delivered yet
  bool pendingRelease_ = false;
  float triggerVelocity_ = 0;
};

}  // namespace lc

// LightCeilingEffects - portable LED layout and audio-reactive effects.
//
// Shared by the Teensy firmware and the PC simulator (sim/), so it must stay
// plain C++17: no Arduino APIs, no platform headers.
//
// Data flow per frame (driven by lc::Show):
//   AudioFrame (band levels 0-1) -> AudioAnalyzer -> AudioFeatures
//   Effect::render(layout, audio, features) -> Rgb[] linear light -> toBytes() -> LED values
//
// Writing an effect: see effects/EFFECTS_GUIDE.md.
#pragma once

#include "lc/Types.h"
#include "lc/AudioFeatures.h"
#include "lc/Catalog.h"
#include "lc/BandNormalizer.h"
#include "lc/BeatClock.h"
#include "lc/Noise.h"
#include "lc/Palette.h"
#include "lc/Layout.h"
#include "lc/Effect.h"
#include "lc/Effects.h"
#include "lc/Show.h"

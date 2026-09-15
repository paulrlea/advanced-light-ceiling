#include "Effects.h"

#include "effects/BassRipple.h"
#include "effects/Pulse.h"
#include "effects/Sparkle.h"
#include "effects/SpectrumBars.h"
#include "effects/WiringTest.h"

namespace lc {

namespace {
SpectrumBars spectrumBars;
BassRipple bassRipple;
Pulse pulse;
WiringTest wiringTest;
Sparkle sparkle;

// Menu order in the simulator and effect numbers on the Teensy: append new effects at the end
// so existing numbers don't change.
Effect* const kEffects[] = {&spectrumBars, &bassRipple, &pulse, &wiringTest, &sparkle};
}  // namespace

uint8_t effectCount() { return sizeof(kEffects) / sizeof(kEffects[0]); }

Effect* effectAt(uint8_t index) { return index < effectCount() ? kEffects[index] : nullptr; }

}  // namespace lc

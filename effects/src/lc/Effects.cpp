#include "Effects.h"

#include "effects/BassRipple.h"
#include "effects/Pulse.h"
#include "effects/SpectrumBars.h"
#include "effects/WiringTest.h"

namespace lc {

namespace {
SpectrumBars spectrumBars;
BassRipple bassRipple;
Pulse pulse;
WiringTest wiringTest;

// Menu order in the simulator (and effect numbers on the Teensy).
Effect* const kEffects[] = {&spectrumBars, &bassRipple, &pulse, &wiringTest};
}  // namespace

uint8_t effectCount() { return sizeof(kEffects) / sizeof(kEffects[0]); }

Effect* effectAt(uint8_t index) { return index < effectCount() ? kEffects[index] : nullptr; }

}  // namespace lc

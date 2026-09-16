#include "Effects.h"

#include "effects/Aurora.h"
#include "effects/BassRipple.h"
#include "effects/BeatTiles.h"
#include "effects/BuildDrop.h"
#include "effects/Chase.h"
#include "effects/Fire.h"
#include "effects/Lava.h"
#include "effects/Pulse.h"
#include "effects/Rain.h"
#include "effects/RainbowFlow.h"
#include "effects/Solid.h"
#include "effects/Sparkle.h"
#include "effects/SpectrumBars.h"
#include "effects/StereoCollide.h"
#include "effects/Tunnel.h"
#include "effects/Waterfall.h"
#include "effects/WiringTest.h"

namespace lc {

namespace {
SpectrumBars spectrumBars;
BassRipple bassRipple;
Pulse pulse;
WiringTest wiringTest;
Sparkle sparkle;
Solid solid;
Rain rain;
Fire fire;
Waterfall waterfall;
StereoCollide stereoCollide;
BeatTiles beatTiles;
Aurora aurora;
Lava lava;
RainbowFlow rainbowFlow;
Chase chase;
Tunnel tunnel;
BuildDrop buildDrop;

// Menu order in the simulator and effect numbers on the Teensy: append new effects at the end
// so existing numbers don't change.
Effect* const kEffects[] = {&spectrumBars, &bassRipple, &pulse, &wiringTest, &sparkle, &solid, &rain, &fire, &waterfall, &stereoCollide, &beatTiles, &aurora, &lava, &rainbowFlow, &chase, &tunnel, &buildDrop};
}  // namespace

uint8_t effectCount() { return sizeof(kEffects) / sizeof(kEffects[0]); }

Effect* effectAt(uint8_t index) { return index < effectCount() ? kEffects[index] : nullptr; }

}  // namespace lc

#include "Effects.h"

#include "effects/Aurora.h"
#include "effects/BassRipple.h"
#include "effects/BeatTiles.h"
#include "effects/BounceRoll.h"
#include "effects/BuildDrop.h"
#include "effects/Chase.h"
#include "effects/DrumKit.h"
#include "effects/Fire.h"
#include "effects/FrequencyRings.h"
#include "effects/KickRush.h"
#include "effects/KickStack.h"
#include "effects/Lava.h"
#include "effects/Lightning.h"
#include "effects/Pulse.h"
#include "effects/Rain.h"
#include "effects/RainbowFlow.h"
#include "effects/Snake.h"
#include "effects/Solid.h"
#include "effects/Sparkle.h"
#include "effects/SpectrumBars.h"
#include "effects/StereoCollide.h"
#include "effects/Tunnel.h"
#include "effects/Vortex.h"
#include "effects/Waterfall.h"
#include "effects/WiringTest.h"

namespace lc {

namespace {
Solid solid;
Aurora aurora;
Lava lava;
RainbowFlow rainbowFlow;
Rain rain;
Fire fire;
Pulse pulse;
Sparkle sparkle;
SpectrumBars spectrumBars;
Waterfall waterfall;
StereoCollide stereoCollide;
BeatTiles beatTiles;
BassRipple bassRipple;
Chase chase;
Tunnel tunnel;
BuildDrop buildDrop;
KickRush kickRush;
BounceRoll bounceRoll;
WiringTest wiringTest;
DrumKit drumKit;
Lightning lightning;
Vortex vortex;
FrequencyRings frequencyRings;
KickStack kickStack;
Snake snake;

// Menu order in the simulator, effect numbers on the Teensy, and the control panel's bank A pads
// (six per page). Grouped by energy, one page each; the wiring test goes last.
//
// Set 2026-09-16, before any LED firmware used the numbers (Kick rush and Bounce roll joined page 3
// the same day, moving Wiring test to page 4). From now on append new effects at the end so existing
// numbers (and the pads the DJ has learned) don't change.
Effect* const kEffects[] = {
    // Page 1: warm-up, cool-down and house lights
    &solid, &aurora, &lava, &rainbowFlow, &rain, &fire,
    // Page 2: groove
    &pulse, &sparkle, &spectrumBars, &waterfall, &stereoCollide, &beatTiles,
    // Page 3: peak time
    &bassRipple, &chase, &tunnel, &buildDrop, &kickRush, &bounceRoll,
    // Page 4: diagnostics
    &wiringTest,
    // Added 2026-10-06
    &drumKit, &lightning, &vortex, &frequencyRings,
    // Added 2026-12-04
    &kickStack, &snake,
};
}  // namespace

uint8_t effectCount() { return sizeof(kEffects) / sizeof(kEffects[0]); }

Effect* effectAt(uint8_t index) { return index < effectCount() ? kEffects[index] : nullptr; }

}  // namespace lc

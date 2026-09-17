// CompileCheck - proves the effects library builds for the Teensy 4.1.
//
// Compile only (from the repo root):
//   arduino-cli compile --fqbn teensy:avr:teensy41 --library effects --warnings all effects/examples/CompileCheck
//
// For timings on the board, flash effects/examples/Benchmark instead.

#include <LightCeilingEffects.h>

lc::Show show;
std::vector<uint8_t> bytes;
lc::AudioFrame audio;

void setup() {
  lc::GridConfig grid;
  show.setGrid(grid);
  bytes.resize(3 * show.layout().size());
  audio.numBands = 32;
}

void loop() {
  for (uint8_t e = 0; e < lc::effectCount(); e++) {
    show.selectEffect(e);
    show.render(audio, millis() / 1000.0, 0.0116f, 1.0f, bytes.data());
  }
}

// CompileCheck - proves the effects library builds for the Teensy 4.1.
//
// Compile only (from the repo root):
//   arduino-cli compile --fqbn teensy:avr:teensy41 --library effects --warnings all effects/examples/CompileCheck
//
// If flashed (this replaces the Visualizer sketch until you reflash it), it also prints how long
// each effect takes per frame on the real board, for the default 600-LED grid. That timing mode
// has not been run on hardware yet.

#include <LightCeilingEffects.h>

lc::Show show;
std::vector<uint8_t> bytes;
lc::AudioFrame audio;

void setup() {
  Serial.begin(115200);
  lc::GridConfig grid;  // 8 strips x 75 LEDs (2.5 m at 30/m), 15 cm apart, 2 outputs would be typical
  show.setGrid(grid);
  bytes.resize(3 * show.layout().size());
  audio.numBands = 32;
}

void loop() {
  const double now = millis() / 1000.0;
  for (int b = 0; b < audio.numBands; b++) {  // a moving test pattern so effects have something to react to
    audio.left[b] = audio.right[b] = 0.5f + 0.5f * std::sin(now * 4.0 + b * 0.4);
  }
  for (uint8_t e = 0; e < lc::effectCount(); e++) {
    show.selectEffect(e);
    const int frames = 50;
    elapsedMicros elapsed;
    for (int f = 0; f < frames; f++) show.render(audio, now + f * 0.0116, 0.0116f, 1.0f, bytes.data());
    Serial.printf("%-16s %6lu us/frame for %u LEDs (budget 11605 us incl. audio processing)\n",
                  show.effect()->name(), (unsigned long)(elapsed / frames), (unsigned)show.layout().size());
  }
  Serial.println();
  delay(2000);
}

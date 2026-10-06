// LED_Test: bring-up sketch for the WS2815 strips on the Teensy 4.1.
//
// Drives the 5 planned outputs (pins 24..28 = LED_D0..LED_D4 on the controller PCB), each
// carrying two 2 m strips chained (120 LEDs at 30/m). Every output gets LEDS_PER_OUTPUT LEDs.
//
// Output order (mapped 2026-10-05 with mode 5): PINS lists the outputs right to left as installed.
// On each output the first strip is the right one of its pair, so LED index order goes strip by
// strip from the rightmost: strips 0..9 run right to left. Data enters every strip at the bottom
// (the 2nd strip of a pair is fed by a return wire), so each strip runs bottom to top.
//
// Colour order: these WS2815 strips are RGB (checked with mode 0 on 2026-09-30), not the usual GRB.
//
// Pin 32 (LED_OE) is driven low: on the PCB it enables the 74AHCT125 shifters. Without the PCB
// it is unused and harmless.
//
// Boots pinned in mode 5 (zones); 'a' starts the auto-cycle through modes 0..4.
// Serial (any baud) commands:
//   0..5  pin a mode      a  resume auto-cycle      + / -  brightness      i  print status
//   0 colour order: whole run red, green, blue, white (1 s each, name printed to serial)
//   1 comet: runs from LED 0 to the end; LED 0 dim green, last LED dim red
//   2 markers: every 10th LED white, strip joins (every 60) magenta, all else off -> count them
//   3 rainbow
//   4 flat white at the brightness cap (look for tint/dimming at the far end = voltage drop)
//   5 zones: each output one colour in PINS order (red, green, blue, yellow, magenta).
//     The first strip on each output is full brightness, the second (after the join) dim, and
//     the first 3 LEDs of the output are white to show where its data enters.

#include <OctoWS2811.h>

const uint8_t PINS[] = {26, 27, 25, 24, 28};   // right to left as installed
const uint8_t NUM_OUTPUTS = sizeof(PINS);
const int LEDS_PER_OUTPUT = 120;   // 2 x 2 m at 30 LEDs/m
const int LEDS_PER_STRIP = 60;     // one 2 m strip, for the join markers
const int NUM_LEDS = LEDS_PER_OUTPUT * NUM_OUTPUTS;
const int PIN_LED_OE = 32;

DMAMEM int displayMemory[LEDS_PER_OUTPUT * NUM_OUTPUTS * 3 / 4];
int drawingMemory[LEDS_PER_OUTPUT * NUM_OUTPUTS * 3 / 4];
OctoWS2811 leds(LEDS_PER_OUTPUT, displayMemory, drawingMemory, WS2811_RGB | WS2811_800kHz,
                NUM_OUTPUTS, PINS);

// Brightness cap. 40/255 keeps full white on all 600 LEDs to roughly 28 W (0.3 W per LED listed).
int brightness = 40;
const int NUM_MODES = 6;
const int NUM_AUTO_MODES = 5;   // the auto-cycle skips zones
int mode = 5;
bool autoCycle = false;
elapsedMillis modeTime;
elapsedMillis frameTime;

static uint8_t scale(int v) { return (uint8_t)((v * brightness) / 255); }

static void setScaled(int i, int r, int g, int b) {
  leds.setPixel(i, scale(r), scale(g), scale(b));
}

static void hsv(int i, uint8_t h, int v) {
  // Integer hue wheel, full saturation.
  int region = h / 43, rem = (h - region * 43) * 6;
  int q = (v * (255 - rem)) / 255, t = (v * rem) / 255;
  switch (region) {
    case 0: setScaled(i, v, t, 0); break;
    case 1: setScaled(i, q, v, 0); break;
    case 2: setScaled(i, 0, v, t); break;
    case 3: setScaled(i, 0, q, v); break;
    case 4: setScaled(i, t, 0, v); break;
    default: setScaled(i, v, 0, q); break;
  }
}

static void clearAll() {
  for (int i = 0; i < NUM_LEDS; i++) leds.setPixel(i, 0);
}

static void printStatus() {
  Serial.printf("mode %d%s, brightness %d/255, %d LEDs on %d output(s), pin", mode,
                autoCycle ? " (auto)" : " (pinned)", brightness, NUM_LEDS, NUM_OUTPUTS);
  for (uint8_t p : PINS) Serial.printf(" %d", p);
  Serial.println();
}

static void setMode(int m) {
  mode = m;
  modeTime = 0;
  clearAll();
  printStatus();
}

static void renderColourOrder() {
  static const char* names[] = {"red", "green", "blue", "white"};
  static int last = -1;
  int step = (modeTime / 1000) % 4;
  if (step != last) {
    Serial.printf("colour order: should be %s\n", names[step]);
    last = step;
  }
  int r = (step == 0 || step == 3) ? 255 : 0;
  int g = (step == 1 || step == 3) ? 255 : 0;
  int b = (step == 2 || step == 3) ? 255 : 0;
  for (int i = 0; i < NUM_LEDS; i++) setScaled(i, r, g, b);
}

static void renderComet() {
  // One pass every 3 s regardless of length.
  float head = (modeTime % 3000) / 3000.0f * NUM_LEDS;
  for (int i = 0; i < NUM_LEDS; i++) {
    float d = head - i;
    int v = (d >= 0 && d < 12) ? (int)(255 * (1.0f - d / 12)) : 0;
    setScaled(i, v, v, v);
  }
  for (int o = 0; o < NUM_OUTPUTS; o++) {
    int first = o * LEDS_PER_OUTPUT, lastLed = first + LEDS_PER_OUTPUT - 1;
    if (head < first || head > first + 1) setScaled(first, 0, 80, 0);
    if (head < lastLed || head > lastLed + 12) setScaled(lastLed, 80, 0, 0);
  }
}

static void renderMarkers() {
  for (int i = 0; i < NUM_LEDS; i++) {
    int k = i % LEDS_PER_OUTPUT;
    if (k % LEDS_PER_STRIP == 0) setScaled(i, 255, 0, 255);
    else if (k % 10 == 0) setScaled(i, 255, 255, 255);
    else leds.setPixel(i, 0);
  }
}

static void renderRainbow() {
  uint8_t base = (uint8_t)(modeTime / 20);
  for (int i = 0; i < NUM_LEDS; i++) hsv(i, (uint8_t)(base + i * 256 / LEDS_PER_OUTPUT), 255);
}

static void renderWhite() {
  for (int i = 0; i < NUM_LEDS; i++) setScaled(i, 255, 255, 255);
}

static void renderZones() {
  static const uint8_t colours[][3] = {
      {255, 0, 0}, {0, 255, 0}, {0, 0, 255}, {255, 180, 0}, {255, 0, 255}};
  static const int numColours = sizeof(colours) / sizeof(colours[0]);
  for (int i = 0; i < NUM_LEDS; i++) {
    int o = i / LEDS_PER_OUTPUT, k = i % LEDS_PER_OUTPUT;
    const uint8_t* c = colours[o % numColours];
    if (k < 3) setScaled(i, 255, 255, 255);
    else if (k < LEDS_PER_STRIP) setScaled(i, c[0], c[1], c[2]);
    else setScaled(i, c[0] / 6, c[1] / 6, c[2] / 6);
  }
}

static void handleSerial() {
  while (Serial.available()) {
    int c = Serial.read();
    if (c >= '0' && c < '0' + NUM_MODES) { autoCycle = false; setMode(c - '0'); }
    else if (c == 'a') { autoCycle = true; setMode(mode % NUM_AUTO_MODES); }
    else if (c == '+') { brightness = min(brightness + 10, 255); printStatus(); }
    else if (c == '-') { brightness = max(brightness - 10, 0); printStatus(); }
    else if (c == 'i') printStatus();
  }
}

void setup() {
  pinMode(PIN_LED_OE, OUTPUT);
  digitalWrite(PIN_LED_OE, LOW);
  Serial.begin(115200);
  leds.begin();
  clearAll();
  leds.show();
  setMode(mode);
}

void loop() {
  handleSerial();
  if (autoCycle && modeTime >= 10000) setMode((mode + 1) % NUM_AUTO_MODES);
  if (frameTime < 10 || leds.busy()) return;   // ~100 frames/s
  frameTime = 0;
  switch (mode) {
    case 0: renderColourOrder(); break;
    case 1: renderComet(); break;
    case 2: renderMarkers(); break;
    case 3: renderRainbow(); break;
    case 4: renderWhite(); break;
    default: renderZones(); break;
  }
  leds.show();
}

// Visualizer - stereo log-band spectrum for music visuals on Teensy 4.1, and the LED ceiling
// firmware: the bands drive the shared effects library (effects/, lc::Show) on the WS2815 strips.
//
// Capture: L (pin 14) on ADC1, R (pin 15) on ADC2, synchronized at 44.1 kHz.
// Every HOP samples (11.6 ms, ~86 frames/s) the latest 2048 samples per
// channel are windowed and FFT'd, then:
//   1. bins are summed into log-spaced bands (equal power per band for pink-ish music)
//   2. a calibrated per-band noise floor is subtracted (spectral gate)
//   3. band levels get fast-attack / slow-release smoothing in dB
//   4. optional per-band normalization pulls each band's long-term level toward the band mean
//   5. an AGC reference follows the loudest band so the display uses its full range
// and each band is output as 0-255. A vocal estimate (measureVocal(): sustained, optionally
// centre-panned sound below 8 kHz) goes through the same scale into the effects' AudioFrame.vocal.
//
// LEDs: two clocks, as in the simulator. Each band frame goes to lc::Show::pushAudio; an LED frame
// is rendered and sent whenever the previous one has finished going out (OctoWS2811, 5 outputs of
// 120 LEDs: ~258 frames/s). The layout is the installed ceiling (README -> Installed strips), the
// same as sim/layouts/default.json.
//
// Build (the effects library lives in this repo, so name it):
//   arduino-cli compile --upload --library effects Visualizer
//
// Serial commands, single letters (at the start of a line):
//   b binary band stream   a ASCII bars   q quiet   i info
//   c calibrate noise floor (input must be silent, ~2 s)
//   r one raw capture (same format as ADC_Check, for tools/spectrum.py)
// Line commands, each ending in a newline: the control panel's contract (Control/PANEL_PLAN.md),
// with the same replies as sim/control_server.py:
//   set <range|attack|release|gamma|norm|normtime> <value>    set defaults 0
//   set fx.<param> <value>   set brightness <0-1>   set strobe <0|1>   set strobe_bpm <40-1000>
//   set palette <0-25>   set color_mode <0-3>   set color_cycle_s <5-600>
//   effect <index|name>   trigger <1|0> [velocity]   list   hello   state   save   ping
//   custompalette <name> <RRGGBB> x2-6   (palette 25: new colours with no firmware or reboot;
//                                         name without spaces, _ shows as a space)

#include <LightCeilingEffects.h>
#include <ADC.h>
#include <EEPROM.h>
#include <OctoWS2811.h>
#include "StripTest.h"
#include <arm_math.h>
#include <arm_const_structs.h>

const uint8_t PIN_L = 14;  // A0 -> ADC1 (library object adc0)
const uint8_t PIN_R = 15;  // A1 -> ADC2 (library object adc1)

// The PIT timer counts at 24 MHz, so the sample rate is exactly 24e6 / TICKS.
const uint32_t TIMER_TICKS = 544;  // 44117.6 Hz
const float FS = 24000000.0f / TIMER_TICKS;
const uint8_t ADC_AVERAGING = 4;  // hardware averaging; 4 x ~2.8 us fits the 22.7 us period

const uint16_t N = 2048;
const uint16_t BINS = N / 2;
const uint16_t HOP = 512;
const float FULL_SCALE = 2048.0f;

const uint8_t NUM_BANDS = 32;
const float F_LOW = 40.0f;
const float F_HIGH = 16000.0f;

// Visual tuning, adjustable at runtime with "set <name> <value>\n"
struct Params {
  float rangeDb;    // dB span from dark to full; smaller = more contrast
  float attackMs;
  float releaseMs;  // shorter = valleys show sooner
  float gamma;      // 1 = linear in dB; ~4 with a 40 dB range approximates linear magnitude
  float norm;       // per-band normalization strength: 0 = off, 1 = every band's average level equalized
  float normTimeS;  // averaging time for per-band normalization
};
const Params DEFAULT_PARAMS = {30.0f, 10.0f, 120.0f, 1.5f, 0.0f, 4.0f};
Params params = DEFAULT_PARAMS;

const float HEADROOM_DB = 3.0f;        // loudest band sits this far below full
const float REF_MIN_DB = -40.0f;       // AGC won't boost quieter than this, keeping noise dark
const float REF_DECAY_DB_PER_S = 6.0f; // AGC recovery speed after loud passages
const float GATE = 2.0f;               // subtract this multiple of the noise floor power
const float NORM_MAX_BOOST_DB = 15.0f; // normalization never lifts a band more than this
const float DEFAULT_NOISE_COUNTS = 6.0f;
const uint16_t CAL_FRAMES = 172;       // ~2 s

// Declared before any function: Arduino inserts generated prototypes above
// the first function definition.
struct Calibration {
  uint32_t magic;
  float floorP[2][NUM_BANDS];
};
const uint32_t CAL_MAGIC = 0xCA1B0000 | (NUM_BANDS << 8) | ADC_AVERAGING;

// ---- LED output: the installed ceiling (README -> Installed strips, mapped 2026-10-05) ----
// 10 x 2 m WS2815 strips at 30/m, two chained per output. LED_PINS lists the outputs right to left
// on each output the first strip is the right one of its pair, running bottom to top; the second
// runs top to bottom through a short end jumper (serpentine wiring / Option B).
// That is sim/layouts/default.json: strip 0 on the right (reverse_strips), first strip starting
// at the bottom of the simulator's picture (reverse_along). With 2 strips per
// output, OctoWS2811's LED index is the layout's LED index.
const uint8_t LED_PINS[] = {26, 27, 25, 24, 28};
const uint8_t LED_OUTPUTS = sizeof(LED_PINS);
const uint16_t STRIPS = 10;
const uint16_t LEDS_PER_STRIP = 60;
const float LED_PITCH_CM = 100.0f / 30.0f;
const float STRIP_SPACING_CM = 30.5f;
const float ROOM_CM = 366.0f;                // strips centred in the room, as in the simulator
const int LEDS_PER_OUTPUT = STRIPS / LED_OUTPUTS * LEDS_PER_STRIP;
const int NUM_LEDS = STRIPS * LEDS_PER_STRIP;
const int PIN_LED_OE = 32;                   // enables the 74AHCT125 shifters on the controller PCB

DMAMEM int ledDisplayMemory[LEDS_PER_OUTPUT * LED_OUTPUTS * 3 / 4];
int ledDrawingMemory[LEDS_PER_OUTPUT * LED_OUTPUTS * 3 / 4];
OctoWS2811 leds(LEDS_PER_OUTPUT, ledDisplayMemory, ledDrawingMemory, WS2811_RGB | WS2811_800kHz,
                LED_OUTPUTS, LED_PINS);  // these strips are RGB, not GRB (checked 2026-09-30)

// Power: the simulator's estimate (0.3 W per LED at full white, a strip listing, not measured)
// against the installed 230 W supply. Frames estimated above the limit are scaled down to it.
const float WATTS_PER_LED = 0.3f;
const float POWER_LIMIT_W = 230.0f;
// Master brightness until a panel sets one or a saved state is loaded.
const float BOOT_BRIGHTNESS = 0.25f;
// A ceiling that has just booted stays dark until a panel speaks, or this long (PANEL_PLAN ->
// Keeping the two in step). The grace applies while a program has the port open but is silent.
const uint32_t BOOT_WAIT_MS = 1500;
const uint32_t BOOT_WAIT_GRACE_MS = 1000;
const uint8_t CONTROL_PROTOCOL = 2;  // as sim/simulator.py

lc::Show show;
lc::AudioFrame audioFrame;
uint8_t ledBytes[3 * NUM_LEDS];
StripTest stripTest;
float brightness = BOOT_BRIGHTNESS;

// `save` stores the live state here, after the noise calibration at address 0.
const int STATE_ADDR = 1024;
const uint32_t STATE_MAGIC = 0x5EA7E002;
const uint16_t MAX_SAVED_PARAMS = 320;
struct SavedState {
  uint32_t magic;
  uint32_t catalog;  // effect parameters are only restored into the same catalog
  uint8_t effect, palette, colorMode, reserved;
  float brightness, strobeBpm, cycleS;
  Params sound;
  uint16_t paramCount;
  float params[MAX_SAVED_PARAMS];  // every effect's parameters, in registry order
};
SavedState saved;
bool stateSaved = false;       // the live state matches what `save` last stored

uint32_t sessionId = 0;        // new every boot; the panel tells a restart from a link blip by it
bool heardFromHost = false;    // anything arrived on the serial port since boot
bool bootWaiting = true;       // dark until a panel speaks or the boot wait runs out
uint32_t bootDarkMs = 0;

double ledTimeS = 0;
uint32_t lastLedUs = 0;
uint32_t ledFrames = 0, ledFramesMark = 0, powerLimitedFrames = 0;
elapsedMillis sinceLedRate;
float ledRate = 0, renderMicrosAvg = 0, analyzerMicrosAvg = 0, vocalMicrosAvg = 0;
uint32_t renderMicrosMax = 0;

const uint32_t RING = 4096;  // power of two, >= N + 2*HOP
uint16_t ringL[RING], ringR[RING];
volatile uint32_t head = 0;
volatile uint32_t overruns = 0;

ADC adc;
IntervalTimer sampleTimer;
float convMicros = 0;

void sampleISR() {
  if (!adc.adc0->isComplete() || !adc.adc1->isComplete()) {
    overruns++;
    return;
  }
  uint32_t h = head;
  ringL[h & (RING - 1)] = adc.adc0->readSingle();
  ringR[h & (RING - 1)] = adc.adc1->readSingle();
  head = h + 1;
  adc.startSynchronizedSingleRead(PIN_L, PIN_R);
}

enum Mode { MODE_QUIET, MODE_ASCII, MODE_BINARY };
Mode mode = MODE_ASCII;

float window[N];
float cplx[2 * N];
float binPower[BINS];
uint16_t frameL[N], frameR[N];

uint16_t bandEdge[NUM_BANDS + 1];  // band b covers bins [bandEdge[b], bandEdge[b+1])
Calibration cal;
bool calFromEeprom = false;

float bandPower[2][NUM_BANDS];  // raw, this frame
float levelDb[2][NUM_BANDS];    // gated + smoothed
uint8_t bandOut[2][NUM_BANDS];

// Vocal estimate (sim/dsp.py vocal_power / process_vocal; keep the two in step): the part of the
// mix below 8 kHz that is sustained (a note) rather than a hit, optionally only where centre-panned.
const float VOCAL_MAX_HZ = 8000.0f;
const uint8_t VOCAL_TIME_FRAMES = 5;   // sustained = median of this many frames (odd)
const uint8_t VOCAL_FREQ_BINS = 17;    // a hit = median of this many neighbouring bins (odd)
const float CENTRE_SHARPNESS = 0.0f;   // how strictly L and R must match; 0 = no centre test (off:
                                       // it lost vocal on the DJ library, calibration/results/vocals.md)
const uint16_t VOCAL_MAX_BINS = 384;
float cplxL[2 * N];                    // the left channel's spectrum, kept for the centre test
float vocalHistory[VOCAL_TIME_FRAMES][VOCAL_MAX_BINS];
float vocalCentre[VOCAL_MAX_BINS];
uint8_t vocalPos = 0;
uint16_t vocalBins = 0;
float vocalPower[NUM_BANDS];
float vocalLevelDb[NUM_BANDS];
uint8_t vocalOut[NUM_BANDS];
float refDb = REF_MIN_DB;

// Per-frame cost, reported by 'i'
float procMicrosAvg = 0, txMicrosAvg = 0;
uint32_t procMicrosMax = 0, txMicrosMax = 0;
uint32_t framesDropped = 0;

uint16_t calCount = 0;  // > 0 while calibrating
float calAccum[2][NUM_BANDS];

const float DT = HOP / FS;
float attackA, releaseA, normA;

// Long-term average gated power per band (L and R combined, so stereo balance
// survives normalization) and the resulting per-band level offset.
float bandAvgP[NUM_BANDS];
float normOffsetDb[NUM_BANDS];
float normShiftDb = 0;  // offset applied to the loudest band; moves the AGC floor with it
const float NORM_SILENCE_DECAY = pow(10.0f, -20.0f * DT / 10.0f);  // averages fall 20 dB/s in silence
const float BELOW_DISPLAY_DB = 6.0f;  // levels are clamped this far under the dark end
// |X|^2 summed over a Hann-windowed full-scale sine's positive-frequency bins
const float POWER_SCALE = 1.0f / (0.09375f * N * N * FULL_SCALE * FULL_SCALE);

void configureAdc(ADC_Module *m) {
  m->setAveraging(ADC_AVERAGING);
  m->setResolution(12);
  m->setConversionSpeed(ADC_CONVERSION_SPEED::MED_SPEED);
  m->setSamplingSpeed(ADC_SAMPLING_SPEED::MED_SPEED);
}

void applyParams() {
  params.rangeDb = constrain(params.rangeDb, 6.0f, 80.0f);
  params.attackMs = constrain(params.attackMs, 1.0f, 500.0f);
  params.releaseMs = constrain(params.releaseMs, 12.0f, 2000.0f);
  params.gamma = constrain(params.gamma, 0.25f, 6.0f);
  params.norm = constrain(params.norm, 0.0f, 1.0f);
  params.normTimeS = constrain(params.normTimeS, 0.5f, 60.0f);
  attackA = 1.0f - exp(-DT * 1000.0f / params.attackMs);
  releaseA = 1.0f - exp(-DT * 1000.0f / params.releaseMs);
  normA = 1.0f - exp(-DT / params.normTimeS);
}

void printParams() {
  Serial.printf("# params: range=%.1f attack=%.1f release=%.1f gamma=%.2f norm=%.2f normtime=%.1f\n",
                params.rangeDb, params.attackMs, params.releaseMs, params.gamma,
                params.norm, params.normTimeS);
}

// Visualizer tuning: "set <name> <value>". Returns false for a name that isn't one of these.
bool setSoundParam(const char *name, float value) {
  if (!strcmp(name, "range")) params.rangeDb = value;
  else if (!strcmp(name, "attack")) params.attackMs = value;
  else if (!strcmp(name, "release")) params.releaseMs = value;
  else if (!strcmp(name, "gamma")) params.gamma = value;
  else if (!strcmp(name, "norm")) {
    params.norm = value;
    refDb = REF_MIN_DB - 80.0f;  // re-acquire the AGC level now instead of decaying at 6 dB/s
  }
  else if (!strcmp(name, "normtime")) params.normTimeS = value;
  else if (!strcmp(name, "defaults")) {
    params = DEFAULT_PARAMS;
    refDb = REF_MIN_DB - 80.0f;
  }
  else return false;
  applyParams();
  return true;
}

void setupBands() {
  for (uint8_t i = 0; i <= NUM_BANDS; i++) {
    float f = F_LOW * pow(F_HIGH / F_LOW, (float)i / NUM_BANDS);
    uint16_t b = (uint16_t)lround(f * N / FS);
    if (i > 0 && b <= bandEdge[i - 1]) b = bandEdge[i - 1] + 1;  // at least one bin per band
    bandEdge[i] = min(b, (uint16_t)BINS);
  }
}

void loadCalibration() {
  EEPROM.get(0, cal);
  calFromEeprom = cal.magic == CAL_MAGIC;
  if (calFromEeprom) return;
  // White noise of sigma counts puts 4*sigma^2/(N*FS^2) normalized power in each bin.
  float perBin = 4.0f * DEFAULT_NOISE_COUNTS * DEFAULT_NOISE_COUNTS / (N * FULL_SCALE * FULL_SCALE);
  for (int c = 0; c < 2; c++)
    for (int b = 0; b < NUM_BANDS; b++)
      cal.floorP[c][b] = perBin * (bandEdge[b + 1] - bandEdge[b]);
}

void printInfo() {
  Serial.printf("# Visualizer  fs=%.2f Hz  N=%u  hop=%u (%.1f fps)  bands=%u  adc avg=%u\n",
                FS, N, HOP, FS / HOP, NUM_BANDS, ADC_AVERAGING);
  Serial.printf("# conversion %.1f us (period %.1f us)  overruns=%lu  noise floor: %s\n",
                convMicros, 1e6f / FS, (unsigned long)overruns,
                calFromEeprom ? "calibrated" : "default (send 'c' during silence)");
  Serial.printf("# per frame: processing avg %.0f us max %lu us | serial write avg %.0f us max %lu us | dropped %lu | budget %.0f us | effects analyzer avg %.0f us | vocal estimate avg %.0f us (%u bins)\n",
                procMicrosAvg, (unsigned long)procMicrosMax, txMicrosAvg, (unsigned long)txMicrosMax,
                (unsigned long)framesDropped, 1e6f * HOP / FS, analyzerMicrosAvg, vocalMicrosAvg, vocalBins);
  Serial.printf("# leds: %d on %u outputs (pins", NUM_LEDS, LED_OUTPUTS);
  for (uint8_t pin : LED_PINS) Serial.printf(" %u", pin);
  Serial.printf("), %.0f frames/s, render avg %.0f us max %lu us, power-limited frames %lu, boot dark %.2f s\n",
                ledRate, renderMicrosAvg, (unsigned long)renderMicrosMax, (unsigned long)powerLimitedFrames,
                bootDarkMs / 1000.0f);
  Serial.printf("# show: effect %u %s, brightness %.2f, palette %u (showing %u), colour mode %u, strobe %s, state %s\n",
                show.effectIndex(), show.effect()->name(), brightness, show.palette(), show.activePalette(),
                show.colorMode(), show.strobe() ? "on" : "off", stateSaved ? "saved" : "not saved");
  printParams();
  Serial.print("# norm_offsets_db:");
  for (uint8_t b = 0; b < NUM_BANDS; b++) Serial.printf(" %.1f", normOffsetDb[b]);
  Serial.println();
  Serial.print("# bands_hz:");
  for (uint8_t i = 0; i <= NUM_BANDS; i++) Serial.printf(" %.1f", bandEdge[i] * FS / N);
  Serial.println();
}

// Copy the N samples ending at sample index `end`.
void snapshot(uint32_t end) {
  for (uint32_t i = 0; i < N; i++) {
    uint32_t idx = (end - N + i) & (RING - 1);
    frameL[i] = ringL[idx];
    frameR[i] = ringR[idx];
  }
}

// FFT of one channel into `spec` (kept for the vocal estimate), then its band powers into `out`.
void measureBands(const uint16_t *x, float *out, float *spec) {
  uint32_t sum = 0;
  for (uint32_t i = 0; i < N; i++) sum += x[i];
  float mean = (float)sum / N;
  for (uint32_t i = 0; i < N; i++) {
    spec[2 * i] = (x[i] - mean) * window[i];
    spec[2 * i + 1] = 0;
  }
  arm_cfft_f32(&arm_cfft_sR_f32_len2048, spec, 0, 1);
  arm_cmplx_mag_squared_f32(spec, binPower, BINS);
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    float p = 0;
    for (uint16_t k = bandEdge[b]; k < bandEdge[b + 1]; k++) p += binPower[k];
    out[b] = p * POWER_SCALE;
  }
}

// Median of n values (n odd), sorting them in place.
float medianOf(float *v, uint8_t n) {
  for (uint8_t i = 1; i < n; i++) {
    float x = v[i];
    int j = i - 1;
    while (j >= 0 && v[j] > x) {
      v[j + 1] = v[j];
      j--;
    }
    v[j + 1] = x;
  }
  return v[n / 2];
}

// The vocal estimate's band powers, from both channels' spectra (cplxL, cplx). Per bin below
// VOCAL_MAX_HZ:
//   1. centre: 2 Re(L R*) / (|L|^2 + |R|^2) is 1 where L and R match in level and phase, 0 for one
//      side only or out of phase; the bin's power is weighted by it ^ CENTRE_SHARPNESS.
//   2. sustained vs hits: the median of the bin over the last VOCAL_TIME_FRAMES frames (h) against
//      the median of VOCAL_FREQ_BINS neighbouring bins this frame (p); the bin keeps h / (h + p).
void measureVocal() {
  for (uint16_t k = 0; k < vocalBins; k++) {
    float lr = cplxL[2 * k], li = cplxL[2 * k + 1], rr = cplx[2 * k], ri = cplx[2 * k + 1];
    float pSum = lr * lr + li * li + rr * rr + ri * ri;
    float score = 1.0f;
    if (CENTRE_SHARPNESS > 0) {
      score = pSum > 0 ? 2.0f * (lr * rr + li * ri) / pSum : 0.0f;
      score = score > 0 ? powf(score, CENTRE_SHARPNESS) : 0.0f;
    }
    vocalCentre[k] = score * 0.5f * pSum;
    vocalHistory[vocalPos][k] = vocalCentre[k];
  }
  vocalPos = (vocalPos + 1) % VOCAL_TIME_FRAMES;

  for (uint8_t b = 0; b < NUM_BANDS; b++) vocalPower[b] = 0;
  const int half = VOCAL_FREQ_BINS / 2;
  uint8_t band = 0;
  for (uint16_t k = 0; k < vocalBins; k++) {
    float t[VOCAL_TIME_FRAMES];
    for (uint8_t i = 0; i < VOCAL_TIME_FRAMES; i++) t[i] = vocalHistory[i][k];
    float h = medianOf(t, VOCAL_TIME_FRAMES);
    float f[VOCAL_FREQ_BINS];
    for (int j = -half; j <= half; j++) f[j + half] = vocalCentre[constrain((int)k + j, 0, (int)vocalBins - 1)];
    float p = medianOf(f, VOCAL_FREQ_BINS);
    float total = h + p;
    float v = total > 0 ? h / total * vocalCentre[k] : 0.0f;
    while (band < NUM_BANDS && k >= bandEdge[band + 1]) band++;
    if (band < NUM_BANDS && k >= bandEdge[band]) vocalPower[band] += v;
  }
  for (uint8_t b = 0; b < NUM_BANDS; b++) vocalPower[b] *= POWER_SCALE;
}

// The vocal bands through the mix's gate, normalization offsets, smoothing and display scale
// (after processFrame), so a vocal level never reads above the mix it came from.
void processVocal() {
  float floorDb = refDb + HEADROOM_DB - params.rangeDb - BELOW_DISPLAY_DB;
  float bottom = refDb + HEADROOM_DB - params.rangeDb;
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    float gated = max(vocalPower[b] - GATE * 0.5f * (cal.floorP[0][b] + cal.floorP[1][b]), 0.0f);
    float db = gated > 0 ? 10.0f * log10(gated) + normOffsetDb[b] : floorDb;
    if (db < floorDb) db = floorDb;
    float &lv = vocalLevelDb[b];
    if (lv < floorDb) lv = floorDb;
    lv += (db - lv) * (db > lv ? attackA : releaseA);
    float v = constrain((lv - bottom) / params.rangeDb, 0.0f, 1.0f);
    if (params.gamma != 1.0f) v = pow(v, params.gamma);
    vocalOut[b] = (uint8_t)(v * 255.0f + 0.5f);
  }
}

// Tracks each band's long-term level and computes the offset that pulls it toward
// the mean across bands. Runs even when norm = 0 so switching it on is instant.
void updateNormalization(const float gatedP[2][NUM_BANDS]) {
  // In silence, a linear-power average would take ~45 s to fall 50 dB, keeping the
  // bass cut (and lowered AGC floor) around long after the music stops.
  float contentP = 0, totalGateP = 0;
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    contentP += gatedP[0][b] + gatedP[1][b];
    totalGateP += GATE * (cal.floorP[0][b] + cal.floorP[1][b]);
  }
  bool silent = contentP < totalGateP;

  float avgDb[NUM_BANDS];
  bool hasContent[NUM_BANDS];
  float sumDb = 0;
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    if (silent) {
      bandAvgP[b] *= NORM_SILENCE_DECAY;
    } else {
      float p = 0.5f * (gatedP[0][b] + gatedP[1][b]);
      bandAvgP[b] += (p - bandAvgP[b]) * normA;
    }
    // A band with no content averages down to the gate level, not to zero,
    // so it can't claim an unbounded boost.
    float gateP = 0.5f * GATE * (cal.floorP[0][b] + cal.floorP[1][b]);
    hasContent[b] = bandAvgP[b] > gateP;
    avgDb[b] = 10.0f * log10(max(bandAvgP[b], gateP));
    sumDb += avgDb[b];
  }
  float meanDb = sumDb / NUM_BANDS;
  int loudest = -1;  // among bands with real content; noise-only bands don't move the AGC floor
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    normOffsetDb[b] = params.norm * min(meanDb - avgDb[b], NORM_MAX_BOOST_DB);
    if (hasContent[b] && (loudest < 0 || avgDb[b] > avgDb[loudest])) loudest = b;
  }
  normShiftDb = loudest >= 0 ? normOffsetDb[loudest] : 0.0f;
}

void processFrame() {
  float gatedP[2][NUM_BANDS];
  for (int c = 0; c < 2; c++)
    for (uint8_t b = 0; b < NUM_BANDS; b++)
      gatedP[c][b] = max(bandPower[c][b] - GATE * cal.floorP[c][b], 0.0f);
  updateNormalization(gatedP);

  // Clamp just under the display's dark end, so the release time alone sets how
  // fast bars fall, whatever the range.
  float floorDb = refDb + HEADROOM_DB - params.rangeDb - BELOW_DISPLAY_DB;
  float frameMax = floorDb;
  for (int c = 0; c < 2; c++) {
    for (uint8_t b = 0; b < NUM_BANDS; b++) {
      float gated = gatedP[c][b];
      float db = gated > 0 ? 10.0f * log10(gated) + normOffsetDb[b] : floorDb;
      if (db < floorDb) db = floorDb;
      float &lv = levelDb[c][b];
      if (lv < floorDb) lv = floorDb;
      lv += (db - lv) * (db > lv ? attackA : releaseA);
      if (lv > frameMax) frameMax = lv;
    }
  }

  refDb = max(frameMax, refDb - REF_DECAY_DB_PER_S * DT);
  // Normalization cuts the dominant band; lower the floor by the same amount so
  // loud-but-normalized music isn't treated as near-silence.
  float refMin = REF_MIN_DB + min(normShiftDb, 0.0f);
  if (refDb < refMin) refDb = refMin;

  float bottom = refDb + HEADROOM_DB - params.rangeDb;
  for (int c = 0; c < 2; c++) {
    for (uint8_t b = 0; b < NUM_BANDS; b++) {
      float v = constrain((levelDb[c][b] - bottom) / params.rangeDb, 0.0f, 1.0f);
      if (params.gamma != 1.0f) v = pow(v, params.gamma);
      bandOut[c][b] = (uint8_t)(v * 255.0f + 0.5f);
    }
  }
}

void updateCalibration() {
  for (int c = 0; c < 2; c++)
    for (uint8_t b = 0; b < NUM_BANDS; b++) calAccum[c][b] += bandPower[c][b];
  if (--calCount > 0) return;
  cal.magic = CAL_MAGIC;
  for (int c = 0; c < 2; c++)
    for (uint8_t b = 0; b < NUM_BANDS; b++) cal.floorP[c][b] = calAccum[c][b] / CAL_FRAMES;
  EEPROM.put(0, cal);
  calFromEeprom = true;
  Serial.println("# calibration saved");
}

void sendBinary() {
  const size_t len = 4 + 2 + 2 * NUM_BANDS;
  if (Serial.availableForWrite() < (int)len) {  // host not keeping up; drop frame
    framesDropped++;
    return;
  }
  uint8_t hdr[6] = {'B', 'N', 'D', '1', NUM_BANDS, (uint8_t)(int8_t)lround(refDb)};
  Serial.write(hdr, sizeof(hdr));
  Serial.write(bandOut[0], NUM_BANDS);
  Serial.write(bandOut[1], NUM_BANDS);
}

void sendAscii() {
  static const char shades[] = " .:-=+*#%@";
  char line[2 * NUM_BANDS + 32];
  char *p = line;
  for (int c = 0; c < 2; c++) {
    *p++ = c ? 'R' : 'L';
    *p++ = '|';
    for (uint8_t b = 0; b < NUM_BANDS; b++) *p++ = shades[bandOut[c][b] * 9 / 255];
    *p++ = '|';
    *p++ = ' ';
  }
  sprintf(p, "ref %.0f dB", refDb);
  Serial.println(line);
}

void sendRaw() {
  Serial.write("RAW0", 4);
  uint16_t n = N;
  float fs = FS;
  Serial.write((uint8_t *)&n, sizeof(n));
  Serial.write((uint8_t *)&fs, sizeof(fs));
  Serial.write((uint8_t *)frameL, sizeof(frameL));
  Serial.write((uint8_t *)frameR, sizeof(frameR));
}

// ---- LED ceiling: lc::Show, the control panel's commands, saved state ----

lc::GridConfig ceilingGrid() {
  lc::GridConfig g;
  g.stripCount = STRIPS;
  g.ledsPerStrip = LEDS_PER_STRIP;
  g.pitchCm = LED_PITCH_CM;
  g.spacingCm = STRIP_SPACING_CM;
  g.originXCm = (ROOM_CM - (STRIPS - 1) * STRIP_SPACING_CM) / 2;  // as sim/layout.py grid_config()
  g.originYCm = (ROOM_CM - LEDS_PER_STRIP * LED_PITCH_CM) / 2;
  g.axis = lc::StripAxis::Vertical;
  g.serpentine = true;
  g.reverseStrips = true;
  g.reverseAlong = true;
  g.outputs = LED_OUTPUTS;
  return g;
}

// Linear light -> what a screen shows, as sim/simulator.py _hex_srgb.
uint8_t srgb8(float linear) { return (uint8_t)lroundf(255.0f * powf(constrain(linear, 0.0f, 1.0f), 1.0f / 2.2f)); }

void printParamLine(const char *setting, float lo, float hi, float def, float step, float value,
                    const char *unit, const char *description) {
  Serial.printf("# param %s %g %g %g %g %g | %s | %s\n", setting, lo, hi, def, step, value, unit, description);
}

const char *const SOUND_NAMES[] = {"range", "attack", "release", "gamma", "norm", "normtime"};

float soundValue(uint8_t i) {
  const float v[] = {params.rangeDb, params.attackMs, params.releaseMs, params.gamma, params.norm, params.normTimeS};
  return v[i];
}

void printHello() {
  Serial.printf("# device teensy | proto %u | catalog %08lx | session %08lx | uptime %.1f | waiting %u "
                "| effects %u | leds %d | source teensy | striptest 1 | strips %u | leds_per_strip %u | outputs %u | reverse_strips 1\n",
                CONTROL_PROTOCOL, (unsigned long)lc::catalogHash(), (unsigned long)sessionId, millis() / 1000.0f,
                bootWaiting ? 1 : 0, lc::effectCount(), NUM_LEDS, STRIPS, LEDS_PER_STRIP, LED_OUTPUTS);
}

void printState() {
  lc::Effect *e = show.effect();
  Serial.printf("# selected %u %s\n", show.effectIndex(), e->name());
  for (uint8_t i = 0; i < e->paramCount(); i++) Serial.printf("# value fx.%s %g\n", e->param(i).name, e->param(i).value);
  Serial.printf("# value brightness %g\n", brightness);
  Serial.printf("# value strobe %u\n", show.strobe() ? 1 : 0);
  Serial.printf("# value strobe_bpm %g\n", show.strobeBpm());
  Serial.printf("# value palette %u\n", show.palette());
  Serial.printf("# value color_mode %u\n", show.colorMode());
  Serial.printf("# value color_cycle_s %g\n", show.colorCycleS());
  Serial.printf("# active_palette %u %s\n", show.activePalette(), lc::paletteName(show.activePalette()));
  for (uint8_t i = 0; i < 6; i++) Serial.printf("# value %s %g\n", SOUND_NAMES[i], soundValue(i));
  Serial.printf("# saved %u\n", stateSaved ? 1 : 0);
  Serial.println("# end");
}

// Everything the panel needs to build its pages (format: sim/control_server.py).
void printList() {
  for (uint8_t i = 0; i < lc::effectCount(); i++) {
    lc::Effect *e = lc::effectAt(i);
    Serial.printf("# effect %u %s | %s | trigger %s | palette %d\n", i, e->name(), e->description(),
                  e->triggerLabel() ? e->triggerLabel() : "", e->signaturePalette());
  }
  for (uint8_t i = 0; i < lc::paletteCount(); i++) {
    Serial.printf("# palette %u %s |", i, lc::paletteName(i));
    const lc::Palette &pal = lc::paletteAt(i);
    for (uint8_t k = 0; k < lc::kPaletteSize; k++)
      Serial.printf(" #%02x%02x%02x", srgb8(pal.colors[k].r), srgb8(pal.colors[k].g), srgb8(pal.colors[k].b));
    Serial.println();
  }
  lc::Effect *e = show.effect();
  Serial.printf("# selected %u %s\n", show.effectIndex(), e->name());
  char setting[48];
  for (uint8_t i = 0; i < e->paramCount(); i++) {
    const lc::Param &prm = e->param(i);
    snprintf(setting, sizeof(setting), "fx.%s", prm.name);
    printParamLine(setting, prm.minValue, prm.maxValue, prm.defaultValue, prm.step, prm.value, "", prm.description);
  }
  printParamLine("brightness", 0, 1, 1, 0, brightness, "", "Master brightness, applied after the effect");
  printParamLine("strobe", 0, 1, 0, 1, show.strobe() ? 1 : 0, "",
                 "Manual strobe overlay: flashes the whole ceiling over the effect");
  printParamLine("strobe_bpm", lc::Show::kMinStrobeBpm, lc::Show::kMaxStrobeBpm, lc::Show::kDefaultStrobeBpm, 4,
                 show.strobeBpm(), "BPM", "Strobe rate; clamped for safety by lc::Show");
  printParamLine("palette", 0, lc::paletteCount() - 1, 0, 1, show.palette(), "",
                 "Global palette (the keys): recolours what is running");
  printParamLine("color_mode", 0, lc::Show::kColorModeCount - 1, 0, 1, show.colorMode(), "",
                 "On effect change: 0 effect defaults, 1 hold, 2 random, 3 cycle");
  printParamLine("color_cycle_s", lc::Show::kMinCycleS, lc::Show::kMaxCycleS, lc::Show::kDefaultCycleS, 5,
                 show.colorCycleS(), "s", "Cycle mode: seconds per palette");
  // Limits as applyParams(); steps and descriptions as sim/dsp.py PARAM_INFO.
  printParamLine("range", 6, 80, DEFAULT_PARAMS.rangeDb, 1, params.rangeDb, "dB",
                 "dB span from dark to full; smaller = more contrast");
  printParamLine("attack", 1, 500, DEFAULT_PARAMS.attackMs, 1, params.attackMs, "ms", "ms for bars to rise");
  printParamLine("release", 12, 2000, DEFAULT_PARAMS.releaseMs, 1, params.releaseMs, "ms", "ms for bars to fall");
  printParamLine("gamma", 0.25f, 6, DEFAULT_PARAMS.gamma, 0.05f, params.gamma, "",
                 "contrast curve: 1 = linear in dB, higher = peaks pop");
  printParamLine("norm", 0, 1, DEFAULT_PARAMS.norm, 0.05f, params.norm, "",
                 "per-band normalization strength: tames constant bass, lifts quiet bands");
  printParamLine("normtime", 0.5f, 60, DEFAULT_PARAMS.normTimeS, 0.5f, params.normTimeS, "s",
                 "seconds of music the normalization averages over");
  Serial.println("# source teensy");
  Serial.println("# sound live");
  Serial.println("# end");
}

uint16_t totalEffectParams() {
  uint16_t n = 0;
  for (uint8_t i = 0; i < lc::effectCount(); i++) n += lc::effectAt(i)->paramCount();
  return n;
}

void saveState() {
  uint16_t count = totalEffectParams();
  if (count > MAX_SAVED_PARAMS) {
    Serial.printf("err %u effect parameters, room for %u: raise MAX_SAVED_PARAMS\n", count, MAX_SAVED_PARAMS);
    return;
  }
  saved.magic = STATE_MAGIC;
  saved.catalog = lc::catalogHash();
  saved.effect = show.effectIndex();
  saved.palette = show.palette();
  saved.colorMode = show.colorMode();
  saved.reserved = 0;
  saved.brightness = brightness;
  saved.strobeBpm = show.strobeBpm();
  saved.cycleS = show.colorCycleS();
  saved.sound = params;
  saved.paramCount = count;
  uint16_t k = 0;
  for (uint8_t i = 0; i < lc::effectCount(); i++) {
    lc::Effect *e = lc::effectAt(i);
    for (uint8_t j = 0; j < e->paramCount(); j++) saved.params[k++] = e->param(j).value;
  }
  for (; k < MAX_SAVED_PARAMS; k++) saved.params[k] = 0;
  elapsedMillis took;
  EEPROM.put(STATE_ADDR, saved);  // writes only the bytes that changed
  stateSaved = true;
  Serial.printf("ok saved (%lu ms)\n", (unsigned long)(uint32_t)took);
}

// Boots into the saved state. Effect parameters only come back into the same catalog: with
// effects added or changed since, the stored list no longer lines up.
void loadState() {
  EEPROM.get(STATE_ADDR, saved);
  if (saved.magic != STATE_MAGIC) return;
  params = saved.sound;
  applyParams();
  brightness = constrain(saved.brightness, 0.0f, 1.0f);
  show.setStrobeBpm(saved.strobeBpm);
  show.setColorCycleS(saved.cycleS);
  show.setColorMode(saved.colorMode);
  show.setPalette(saved.palette);
  const bool sameCatalog = saved.catalog == lc::catalogHash() && saved.paramCount == totalEffectParams();
  if (sameCatalog) {
    uint16_t k = 0;
    for (uint8_t i = 0; i < lc::effectCount(); i++) {
      lc::Effect *e = lc::effectAt(i);
      for (uint8_t j = 0; j < e->paramCount(); j++) e->setParam(j, saved.params[k++]);
    }
  }
  if (saved.effect < lc::effectCount()) show.selectEffect(saved.effect);
  stateSaved = sameCatalog;
}

// "set <name> <value>": effect parameters, show settings, or Visualizer tuning.
void handleSet(const char *rest) {
  char name[48];
  float value;
  if (sscanf(rest, "%47s %f", name, &value) != 2) {
    Serial.println("err usage: set <name> <value>, or set defaults 0");
    return;
  }
  if (!strncmp(name, "fx.", 3)) {
    lc::Effect *e = show.effect();
    int k = e->findParam(name + 3);
    if (k < 0) {
      Serial.printf("err '%s' has no parameter '%s'\n", e->name(), name + 3);
      return;
    }
    e->setParam(k, value);
    Serial.printf("ok %s %g\n", name, e->param(k).value);
  } else if (!strcmp(name, "brightness")) {
    brightness = constrain(value, 0.0f, 1.0f);
    Serial.printf("ok brightness %g\n", brightness);
  } else if (!strcmp(name, "strobe")) {
    show.setStrobe(value >= 0.5f);  // never saved: the strobe is only ever a held control
    Serial.printf("ok strobe %u\n", show.strobe() ? 1 : 0);
    return;
  } else if (!strcmp(name, "strobe_bpm")) {
    show.setStrobeBpm(value);
    Serial.printf("ok strobe_bpm %g\n", show.strobeBpm());
  } else if (!strcmp(name, "palette")) {
    long index = lroundf(value);
    if (index < 0 || index >= lc::paletteCount()) {
      Serial.printf("err palette %g out of range 0-%u\n", value, lc::paletteCount() - 1);
      return;
    }
    show.setPalette((uint8_t)index);
    Serial.printf("ok palette %ld\n", index);
  } else if (!strcmp(name, "color_mode")) {
    long colorMode = lroundf(value);
    if (colorMode < 0 || colorMode >= lc::Show::kColorModeCount) {
      Serial.printf("err color_mode %g out of range 0-%u\n", value, lc::Show::kColorModeCount - 1);
      return;
    }
    show.setColorMode((uint8_t)colorMode);
    Serial.printf("ok color_mode %ld\n", colorMode);
  } else if (!strcmp(name, "color_cycle_s")) {
    show.setColorCycleS(value);
    Serial.printf("ok color_cycle_s %g\n", show.colorCycleS());
  } else if (setSoundParam(name, value)) {
    printParams();  // the reply tools/visualizer.py reads
  } else {
    Serial.printf("err unknown setting '%s'\n", name);
    return;
  }
  stateSaved = false;
}

void handleEffect(const char *which) {
  int index = -1;
  if (isdigit((unsigned char)which[0])) {
    index = atoi(which);
  } else {
    for (uint8_t i = 0; i < lc::effectCount(); i++)
      if (!strcasecmp(which, lc::effectAt(i)->name())) index = i;
  }
  if (index < 0 || index >= lc::effectCount() || !show.selectEffect((uint8_t)index)) {
    Serial.printf("err no such effect '%s'\n", which);
    return;
  }
  stateSaved = false;
  renderMicrosMax = 0;  // `i` then reports this effect's slowest frame
  // Random colour mode picks a palette by itself; report it so a mirroring panel stays right.
  Serial.printf("ok effect %d %s\n# report palette %u\n", index, show.effect()->name(), show.palette());
}

void handleTrigger(const char *rest) {
  float down = 1, velocity = 1;
  sscanf(rest, "%f %f", &down, &velocity);
  show.setTrigger(down >= 0.5f, constrain(velocity, 0.0f, 1.0f));
  Serial.printf("ok trigger %u\n", down >= 0.5f ? 1 : 0);
}

// custompalette <name> <RRGGBB> ...: replaces palette 25 (lc::kPaletteCustom) at run time.
void handleCustomPalette(const char *rest) {
  char name[24] = {0};
  int n = 0;
  while (*rest == ' ') ++rest;
  while (*rest && *rest != ' ' && n < (int)sizeof(name) - 1) {
    name[n++] = *rest == '_' ? ' ' : *rest;
    ++rest;
  }
  while (*rest && *rest != ' ') ++rest;
  uint32_t rgb[lc::kMaxCustomStops];
  uint8_t count = 0;
  while (*rest) {
    while (*rest == ' ') ++rest;
    if (!*rest) break;
    char *end;
    const unsigned long v = strtoul(rest, &end, 16);
    if (end - rest != 6 || count >= lc::kMaxCustomStops) { count = 0; break; }
    rgb[count++] = v;
    rest = end;
  }
  if (!n || !lc::setCustomPalette(name, rgb, count)) {
    Serial.println("err custompalette expects <name> and 2-6 RRGGBB colours");
    return;
  }
  show.customPaletteChanged();
  Serial.printf("ok custompalette %s %u\n", lc::paletteName(lc::kPaletteCustom), count);
}

void handleLine(char *line) {
  while (*line == ' ' || *line == '\t') line++;
  char word[16] = "";
  int used = 0;
  if (sscanf(line, "%15s%n", word, &used) != 1) return;
  const char *rest = line + used;
  while (*rest == ' ' || *rest == '\t') rest++;
  if (!strcmp(word, "striptest")) {
    if (!strcmp(rest, "off")) {
      stripTest.stop();
      Serial.println("ok striptest off");
    } else {
      int strip, r, g, b, percent;
      char extra;
      if (sscanf(rest, "%d %d %d %d %d %c", &strip, &r, &g, &b, &percent, &extra) == 5 &&
          stripTest.start(strip, r, g, b, percent, STRIPS, millis()))
        Serial.printf("ok striptest %d\n", strip);
      else Serial.println("err striptest expects strip(0-based) R G B brightness(1-25), or off");
    }
  }
  else if (!strcmp(word, "set")) handleSet(rest);
  else if (!strcmp(word, "effect")) handleEffect(rest);
  else if (!strcmp(word, "trigger")) handleTrigger(rest);
  else if (!strcmp(word, "list")) printList();
  else if (!strcmp(word, "hello")) printHello();
  else if (!strcmp(word, "state")) printState();
  else if (!strcmp(word, "save")) saveState();
  else if (!strcmp(word, "dmx")) {
    // Polled, bounded ASCII reply; old clients and BND1 remain unchanged.
    const lc::Rgb c = show.cueColor();
    // Optional: up to kMaxDmxPoints XY sample points in cm (the room fixtures that follow the ceiling).
    constexpr int kMaxDmxPoints = 12;
    float xy[kMaxDmxPoints * 2];
    int count = 0;
    bool spatial = true;
    for (const char* p = rest; *p;) {
      char* end;
      const float v = strtof(p, &end);
      if (end == p) { spatial = false; break; }
      if (count >= kMaxDmxPoints * 2 || !std::isfinite(v) || v < 0 || v > 100000) { spatial = false; break; }
      xy[count++] = v;
      p = end;
      while (*p == ' ') ++p;
    }
    if (count == 0 || count % 2) spatial = false;
    if (*rest && !spatial) { Serial.println("err dmx expects 1-12 finite XY pairs in cm"); return; }
    char reply[512];
    int n = snprintf(reply, sizeof(reply),
      "# dmx %u %08lx %lu %lu %lu %.3f %.3f %.3f %.3f %.3f %u %u %.3f",
      spatial ? 2 : 1, (unsigned long)sessionId, (unsigned long)millis(),
      (unsigned long)show.audioSequence(), (unsigned long)show.bassHitCount(),
      show.bassHitAge(), show.features().bass, c.r, c.g, c.b,
      show.effectIndex(), show.activePalette(), brightness);
    if (spatial) {
      for (int i = 0; i < count / 2; ++i) {
        const lc::Rgb sample = show.sampleColor(xy[i*2], xy[i*2+1]);
        n += snprintf(reply+n, sizeof(reply)-n, " %.3f %.3f %.3f", sample.r, sample.g, sample.b);
      }
    }
    n += snprintf(reply+n, sizeof(reply)-n, "\n");
    if (n > 0 && n < (int)sizeof(reply) && Serial.availableForWrite() >= n)
      Serial.write((const uint8_t*)reply, n);
  }
  else if (!strcmp(word, "custompalette")) handleCustomPalette(rest);
  else if (!strcmp(word, "ping")) Serial.println("ok");
  else Serial.printf("err unknown command '%s'\n", word);
}

// Single-letter commands, at the start of a line. Returns false for anything else.
bool handleKey(char ch) {
  switch (ch) {
    case 'b': mode = MODE_BINARY; return true;
    case 'a': mode = MODE_ASCII; return true;
    case 'q': mode = MODE_QUIET; return true;
    case 'i': printInfo(); return true;
    case 'r':
      snapshot(head);
      sendRaw();
      return true;
    case 'c':
      memset(calAccum, 0, sizeof(calAccum));
      calCount = CAL_FRAMES;
      Serial.println("# calibrating noise floor - keep the input silent");
      return true;
  }
  return false;
}

char cmdLine[256];  // room for `dmx` with up to 12 XY sample points
uint8_t cmdLen = 0;

void handleSerial() {
  while (Serial.available()) {
    char ch = Serial.read();
    heardFromHost = true;  // any contact ends the boot wait, reads included
    if (ch == '\n' || ch == '\r') {
      if (cmdLen) {
        cmdLine[cmdLen] = 0;
        cmdLen = 0;
        handleLine(cmdLine);
      }
      continue;
    }
    if (cmdLen == 0 && handleKey(ch)) continue;
    if (cmdLen < sizeof(cmdLine) - 1) cmdLine[cmdLen++] = ch;
  }
}

// Scales the frame down if its estimated draw is over POWER_LIMIT_W.
void limitPower() {
  uint32_t sum = 0;
  for (int i = 0; i < 3 * NUM_LEDS; i++) sum += ledBytes[i];
  const float watts = sum / (3.0f * 255.0f) * WATTS_PER_LED;
  if (watts <= POWER_LIMIT_W) return;
  const uint32_t scale = (uint32_t)(POWER_LIMIT_W / watts * 65536.0f);
  for (int i = 0; i < 3 * NUM_LEDS; i++) ledBytes[i] = (uint8_t)((ledBytes[i] * scale) >> 16);
  powerLimitedFrames++;
}

void endBootWait(const char *why) {
  bootWaiting = false;
  bootDarkMs = millis();
  if (Serial) Serial.printf("# boot: dark for %.2fs, then %s\n", bootDarkMs / 1000.0f, why);
}

void renderLeds() {
  const uint32_t now = micros();
  float dt = (now - lastLedUs) * 1e-6f;
  lastLedUs = now;
  if (dt > 0.1f) dt = 0.1f;
  ledTimeS += dt;

  elapsedMicros took;
  show.render(ledTimeS, dt, brightness, ledBytes);
  stripTest.apply(ledBytes, STRIPS, LEDS_PER_STRIP, millis());
  limitPower();
  if (bootWaiting) {
    // Counted from boot, since the panel compares uptimes. A program holding the port open is
    // probably a panel about to speak: give it a moment rather than light up and be corrected.
    if (heardFromHost) endBootWait("a panel took over");
    else if (millis() > BOOT_WAIT_MS + (Serial ? BOOT_WAIT_GRACE_MS : 0)) endBootWait("no panel answered; running the saved state");
    else memset(ledBytes, 0, sizeof(ledBytes));
  }
  for (int i = 0; i < NUM_LEDS; i++) {
    // Same physical numbering as the simulator's strip tester: left to right.
    // Wiring indices run right to left. Swap all of strips 5/6 and the first
    // half of strip 4 measured from its data input, including during strip tests.
    const int stripFromLeft = STRIPS - i / LEDS_PER_STRIP;
    const int indexFromDataInput = i % LEDS_PER_STRIP;
    const bool swapRG = stripFromLeft == 5 || stripFromLeft == 6 ||
                        (stripFromLeft == 4 && indexFromDataInput < LEDS_PER_STRIP / 2);
    leds.setPixel(i, ledBytes[3 * i + (swapRG ? 1 : 0)],
                     ledBytes[3 * i + (swapRG ? 0 : 1)], ledBytes[3 * i + 2]);
  }
  leds.show();
  const uint32_t us = took;
  renderMicrosAvg += (us - renderMicrosAvg) * 0.02f;
  renderMicrosMax = max(renderMicrosMax, us);

  ledFrames++;
  if (sinceLedRate >= 1000) {
    ledRate = (ledFrames - ledFramesMark) * 1000.0f / sinceLedRate;
    ledFramesMark = ledFrames;
    sinceLedRate = 0;
  }
}

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  pinMode(PIN_LED_OE, OUTPUT);
  digitalWrite(PIN_LED_OE, LOW);
  leds.begin();
  leds.show();  // all off while booting
  Serial.begin(115200);
  while (!Serial && millis() < 2000) {}

  for (uint32_t i = 0; i < N; i++) window[i] = 0.5f * (1.0f - cos(2.0f * PI * i / (N - 1)));
  setupBands();
  loadCalibration();
  applyParams();
  for (int c = 0; c < 2; c++)
    for (uint8_t b = 0; b < NUM_BANDS; b++) levelDb[c][b] = REF_MIN_DB - 80.0f;
  for (uint8_t b = 0; b < NUM_BANDS; b++) vocalLevelDb[b] = REF_MIN_DB - 80.0f;
  vocalBins = min(min((uint16_t)lround(VOCAL_MAX_HZ * N / FS), VOCAL_MAX_BINS), BINS);

  // The ADC library doesn't disable the pad keeper the way analogRead() does;
  // left on, it drags the ~115k bias network toward 0 V.
  pinMode(PIN_L, INPUT_DISABLE);
  pinMode(PIN_R, INPUT_DISABLE);
  configureAdc(adc.adc0);
  configureAdc(adc.adc1);

  // Timing the conversions also gathers the inputs' noise into the session id.
  const int reps = 2000;
  uint32_t seed = 2166136261u;
  elapsedMicros t;
  for (int i = 0; i < reps; i++) {
    ADC::Sync_result r = adc.analogSynchronizedRead(PIN_L, PIN_R);
    seed = (seed ^ (uint32_t)r.result_adc0) * 16777619u;
    seed = (seed ^ (uint32_t)r.result_adc1) * 16777619u;
  }
  convMicros = (float)t / reps;
  sessionId = seed ^ ARM_DWT_CYCCNT;

  show.setGrid(ceilingGrid());
  loadState();

  adc.startSynchronizedSingleRead(PIN_L, PIN_R);
  sampleTimer.priority(64);
  sampleTimer.begin(sampleISR, (TIMER_TICKS + 0.5f) / 24.0f);  // microseconds
  lastLedUs = micros();
  printInfo();
}

uint32_t frameEnd = 0;
elapsedMillis sinceAscii;

// One band frame, once HOP new samples are in: FFT, bands, output, and the effects' analyzer.
void runAudioFrame() {
  uint32_t h = head;
  if (h < N || h - frameEnd < HOP) return;
  if (h - frameEnd > 2 * HOP) frameEnd = h - HOP;  // fell behind; resync
  frameEnd += HOP;

  elapsedMicros proc;
  snapshot(frameEnd);
  measureBands(frameL, bandPower[0], cplxL);
  measureBands(frameR, bandPower[1], cplx);
  elapsedMicros vocal;
  measureVocal();
  uint32_t vocalUs = vocal;
  if (calCount) updateCalibration();
  processFrame();
  vocal = 0;
  processVocal();
  vocalUs += vocal;
  vocalMicrosAvg += (vocalUs - vocalMicrosAvg) * 0.02f;
  audioFrame.numBands = NUM_BANDS;
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    audioFrame.left[b] = bandOut[0][b] / 255.0f;
    audioFrame.right[b] = bandOut[1][b] / 255.0f;
    audioFrame.vocal[b] = vocalOut[b] / 255.0f;
  }
  audioFrame.agcRefDb = refDb;
  elapsedMicros analyzer;
  show.pushAudio(audioFrame, DT);
  analyzerMicrosAvg += ((uint32_t)analyzer - analyzerMicrosAvg) * 0.02f;
  uint32_t us = proc;
  procMicrosAvg += (us - procMicrosAvg) * 0.02f;
  procMicrosMax = max(procMicrosMax, us);

  if (mode == MODE_BINARY) {
    elapsedMicros tx;
    sendBinary();
    us = tx;
    txMicrosAvg += (us - txMicrosAvg) * 0.02f;
    txMicrosMax = max(txMicrosMax, us);
  }
  if (mode == MODE_ASCII && sinceAscii >= 66) {
    sinceAscii = 0;
    sendAscii();
  }
  static uint16_t blink = 0;
  if (++blink % 43 == 0) digitalToggle(LED_BUILTIN);
}

void loop() {
  handleSerial();
  runAudioFrame();
  // An LED frame as soon as the previous one has gone out (~258/s with 120 LEDs per output).
  if (!leds.busy()) renderLeds();
}

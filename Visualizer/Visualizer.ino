// Visualizer - stereo log-band spectrum for music visuals on Teensy 4.1
//
// Capture: L (pin 14) on ADC1, R (pin 15) on ADC2, synchronized at 44.1 kHz.
// Every HOP samples (11.6 ms, ~86 frames/s) the latest 2048 samples per
// channel are windowed and FFT'd, then:
//   1. bins are summed into log-spaced bands (equal power per band for pink-ish music)
//   2. a calibrated per-band noise floor is subtracted (spectral gate)
//   3. band levels get fast-attack / slow-release smoothing in dB
//   4. optional per-band normalization pulls each band's long-term level toward the band mean
//   5. an AGC reference follows the loudest band so the display uses its full range
// and each band is output as 0-255.
//
// Serial commands: b binary band stream   a ASCII bars   q quiet   i info
//                  c calibrate noise floor (input must be silent, ~2 s)
//                  r one raw capture (same format as ADC_Check, for tools/spectrum.py)
//                  set <range|attack|release|gamma|norm|normtime> <value>\n   set defaults 0\n

#include <ADC.h>
#include <EEPROM.h>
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

// Handles "set <name> <value>" (the leading 's' has already been consumed).
void handleSet(const char *line) {
  char name[16];
  float value;
  if (sscanf(line, "%*s %15s %f", name, &value) != 2) {
    Serial.println("# usage: set <range|attack|release|gamma|norm|normtime> <value>, or set defaults 0");
    return;
  }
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
  else {
    Serial.printf("# unknown parameter '%s'\n", name);
    return;
  }
  applyParams();
  printParams();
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
  Serial.printf("# per frame: processing avg %.0f us max %lu us | serial write avg %.0f us max %lu us | dropped %lu | budget %.0f us\n",
                procMicrosAvg, (unsigned long)procMicrosMax, txMicrosAvg, (unsigned long)txMicrosMax,
                (unsigned long)framesDropped, 1e6f * HOP / FS);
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

void measureBands(const uint16_t *x, float *out) {
  uint32_t sum = 0;
  for (uint32_t i = 0; i < N; i++) sum += x[i];
  float mean = (float)sum / N;
  for (uint32_t i = 0; i < N; i++) {
    cplx[2 * i] = (x[i] - mean) * window[i];
    cplx[2 * i + 1] = 0;
  }
  arm_cfft_f32(&arm_cfft_sR_f32_len2048, cplx, 0, 1);
  arm_cmplx_mag_squared_f32(cplx, binPower, BINS);
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    float p = 0;
    for (uint16_t k = bandEdge[b]; k < bandEdge[b + 1]; k++) p += binPower[k];
    out[b] = p * POWER_SCALE;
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

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);
  while (!Serial && millis() < 2000) {}

  for (uint32_t i = 0; i < N; i++) window[i] = 0.5f * (1.0f - cos(2.0f * PI * i / (N - 1)));
  setupBands();
  loadCalibration();
  applyParams();
  for (int c = 0; c < 2; c++)
    for (uint8_t b = 0; b < NUM_BANDS; b++) levelDb[c][b] = REF_MIN_DB - 80.0f;

  // The ADC library doesn't disable the pad keeper the way analogRead() does;
  // left on, it drags the ~115k bias network toward 0 V.
  pinMode(PIN_L, INPUT_DISABLE);
  pinMode(PIN_R, INPUT_DISABLE);
  configureAdc(adc.adc0);
  configureAdc(adc.adc1);

  const int reps = 2000;
  elapsedMicros t;
  for (int i = 0; i < reps; i++) adc.analogSynchronizedRead(PIN_L, PIN_R);
  convMicros = (float)t / reps;

  adc.startSynchronizedSingleRead(PIN_L, PIN_R);
  sampleTimer.priority(64);
  sampleTimer.begin(sampleISR, (TIMER_TICKS + 0.5f) / 24.0f);  // microseconds
  printInfo();
}

uint32_t frameEnd = 0;
elapsedMillis sinceAscii;

char cmdLine[48];
uint8_t cmdLen = 0;
bool inCmdLine = false;

void loop() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (inCmdLine) {
      if (ch == '\n' || ch == '\r') {
        cmdLine[cmdLen] = 0;
        inCmdLine = false;
        handleSet(cmdLine);
      } else if (cmdLen < sizeof(cmdLine) - 1) {
        cmdLine[cmdLen++] = ch;
      }
      continue;
    }
    switch (ch) {
      case 's':
        inCmdLine = true;
        cmdLen = 0;
        break;
      case 'b': mode = MODE_BINARY; break;
      case 'a': mode = MODE_ASCII; break;
      case 'q': mode = MODE_QUIET; break;
      case 'i': printInfo(); break;
      case 'r':
        snapshot(head);
        sendRaw();
        break;
      case 'c':
        memset(calAccum, 0, sizeof(calAccum));
        calCount = CAL_FRAMES;
        Serial.println("# calibrating noise floor - keep the input silent");
        break;
    }
  }

  uint32_t h = head;
  if (h < N || h - frameEnd < HOP) return;
  if (h - frameEnd > 2 * HOP) frameEnd = h - HOP;  // fell behind; resync
  frameEnd += HOP;

  elapsedMicros proc;
  snapshot(frameEnd);
  measureBands(frameL, bandPower[0]);
  measureBands(frameR, bandPower[1]);
  if (calCount) updateCalibration();
  processFrame();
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

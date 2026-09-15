// ADC_Check - stereo ADC + FFT test for Teensy 4.1
//
// L (pin 14 / A0) is sampled by ADC1, R (pin 15 / A1) by ADC2, both started on
// the same timer tick so the channels are time-aligned. Each frame is Hann
// windowed and run through CMSIS-DSP's 2048-point FFT.
//
// Serial commands (single characters):
//   t  text summary ~4x/s (default)     b  binary spectrum stream (~20 fps)
//   r  one raw capture (binary)         q  quiet
//   i  print configuration / timing info

#include <ADC.h>
#include <arm_math.h>
#include <arm_const_structs.h>

const uint8_t PIN_L = 14;  // A0 -> ADC1 (library object adc0)
const uint8_t PIN_R = 15;  // A1 -> ADC2 (library object adc1)

// The PIT timer counts at 24 MHz, so the sample rate is exactly 24e6 / TICKS.
const uint32_t TIMER_TICKS = 544;  // 44117.6 Hz
const float FS = 24000000.0f / TIMER_TICKS;

const uint16_t N = 2048;
const uint16_t BINS = N / 2;
const float FULL_SCALE = 2048.0f;  // peak amplitude (counts) of a full-scale 12-bit sine
const float VREF = 3.3f;

const uint32_t RING = 4096;  // power of two, >= N
uint16_t ringL[RING], ringR[RING];
volatile uint32_t head = 0;  // total samples captured
volatile uint32_t overruns = 0;

// Declared before any function: Arduino inserts generated prototypes above
// the first function definition, and they reference this type.
struct ChannelStats {
  float mean, acRms;
  uint16_t vmin, vmax;
  float peakHz, peakDb, sinadDb;
};

ADC adc;
IntervalTimer sampleTimer;
float convMicros = 0;

// Results of the previous tick's conversion are stored, then the next
// synchronized conversion is started, so the start instants are timer-exact.
void sampleISR() {
  if (!adc.adc0->isComplete() || !adc.adc1->isComplete()) {
    overruns++;  // conversion slower than the sample period; let it finish
    return;
  }
  uint32_t h = head;
  ringL[h & (RING - 1)] = adc.adc0->readSingle();
  ringR[h & (RING - 1)] = adc.adc1->readSingle();
  head = h + 1;
  adc.startSynchronizedSingleRead(PIN_L, PIN_R);
}

enum Mode { MODE_QUIET, MODE_TEXT, MODE_BINARY };
Mode mode = MODE_TEXT;

float window[N];
float cplx[2 * N];
float mag[BINS];
float dbL[BINS], dbR[BINS];
uint16_t frameL[N], frameR[N];

void configureAdc(ADC_Module *m) {
  m->setAveraging(1);
  m->setResolution(12);
  m->setConversionSpeed(ADC_CONVERSION_SPEED::MED_SPEED);
  m->setSamplingSpeed(ADC_SAMPLING_SPEED::MED_SPEED);
}

void printInfo() {
  Serial.printf("# ADC_Check  fs=%.2f Hz  N=%u  bin=%.2f Hz  frame=%.1f ms\n",
                FS, N, FS / N, 1000.0f * N / FS);
  Serial.printf("# L=pin %u (ADC1)  R=pin %u (ADC2)  12-bit, avg 1, Vref %.2f V\n",
                PIN_L, PIN_R, VREF);
  Serial.printf("# synchronized conversion time %.1f us (sample period %.1f us)  overruns=%lu\n",
                convMicros, 1e6f / FS, (unsigned long)overruns);
}

// Snapshot the most recent N samples of both channels.
void snapshot(uint32_t h) {
  for (uint32_t i = 0; i < N; i++) {
    uint32_t idx = (h - N + i) & (RING - 1);
    frameL[i] = ringL[idx];
    frameR[i] = ringR[idx];
  }
}

void analyze(const uint16_t *x, float *db, ChannelStats &st) {
  uint32_t sum = 0;
  uint16_t lo = 0xFFFF, hi = 0;
  for (uint32_t i = 0; i < N; i++) {
    sum += x[i];
    if (x[i] < lo) lo = x[i];
    if (x[i] > hi) hi = x[i];
  }
  float mean = (float)sum / N;
  float acc = 0;
  for (uint32_t i = 0; i < N; i++) {
    float v = x[i] - mean;
    acc += v * v;
    cplx[2 * i] = v * window[i];
    cplx[2 * i + 1] = 0;
  }
  st.mean = mean;
  st.acRms = sqrt(acc / N);
  st.vmin = lo;
  st.vmax = hi;

  arm_cfft_f32(&arm_cfft_sR_f32_len2048, cplx, 0, 1);
  arm_cmplx_mag_f32(cplx, mag, BINS);

  // Hann coherent gain is 0.5: sine amplitude = 2*|X| / (N*0.5)
  const float ampScale = 4.0f / N / FULL_SCALE;
  uint16_t k = 3;
  for (uint16_t i = 0; i < BINS; i++) {
    db[i] = 20.0f * log10(mag[i] * ampScale + 1e-9f);
    if (i >= 3 && i < BINS - 1 && mag[i] > mag[k]) k = i;
  }

  // Parabolic interpolation on the dB peak for sub-bin frequency/level.
  float a = db[k - 1], b = db[k], c = db[k + 1];
  float denom = a - 2 * b + c;
  float p = (denom != 0) ? 0.5f * (a - c) / denom : 0;
  st.peakHz = (k + p) * FS / N;
  st.peakDb = b - 0.25f * (a - c) * p;

  // SINAD: power in the peak's main lobe vs. everything else above DC.
  float sig = 0, total = 0;
  for (uint16_t i = 3; i < BINS; i++) {
    float pw = mag[i] * mag[i];
    total += pw;
    if (i + 3 >= k && i <= k + 3) sig += pw;
  }
  st.sinadDb = (total > sig) ? 10.0f * log10(sig / (total - sig)) : 0;
}

void printChannel(const char *name, const ChannelStats &st) {
  Serial.printf("%s dc=%7.1f (%.3fV) min=%4u max=%4u ac=%6.1f rms | peak %8.1f Hz %6.1f dBFS SINAD %5.1f dB%s\n",
                name, st.mean, st.mean * VREF / 4095.0f, st.vmin, st.vmax, st.acRms,
                st.peakHz, st.peakDb, st.sinadDb,
                (st.vmin == 0 || st.vmax == 4095) ? "  CLIPPING" : "");
}

void sendSpectrum() {
  Serial.write("SPEC", 4);
  uint16_t bins = BINS;
  float fs = FS;
  Serial.write((uint8_t *)&bins, sizeof(bins));
  Serial.write((uint8_t *)&fs, sizeof(fs));
  Serial.write((uint8_t *)dbL, sizeof(dbL));
  Serial.write((uint8_t *)dbR, sizeof(dbR));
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
  Serial.begin(115200);  // baud is ignored for USB serial
  while (!Serial && millis() < 2000) {}

  for (uint32_t i = 0; i < N; i++) window[i] = 0.5f * (1.0f - cos(2.0f * PI * i / (N - 1)));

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

uint32_t lastHead = 0;
elapsedMillis sinceText, sinceSpec;

void loop() {
  while (Serial.available()) {
    switch (Serial.read()) {
      case 't': mode = MODE_TEXT; break;
      case 'b': mode = MODE_BINARY; break;
      case 'q': mode = MODE_QUIET; break;
      case 'i': printInfo(); break;
      case 'r':
        snapshot(head);
        sendRaw();
        break;
    }
  }

  uint32_t h = head;
  if (h < N || h - lastHead < N / 2) return;
  lastHead = h;

  bool wantText = mode == MODE_TEXT && sinceText >= 250;
  bool wantSpec = mode == MODE_BINARY && sinceSpec >= 50;
  if (!wantText && !wantSpec) return;

  snapshot(h);
  ChannelStats sl, sr;
  analyze(frameL, dbL, sl);
  analyze(frameR, dbR, sr);
  digitalToggle(LED_BUILTIN);

  if (wantText) {
    sinceText = 0;
    printChannel("L", sl);
    printChannel("R", sr);
    static uint32_t lastOverruns = 0;
    uint32_t ovr = overruns;
    if (ovr != lastOverruns) {
      Serial.printf("# WARNING: %lu sample overruns\n", (unsigned long)(ovr - lastOverruns));
      lastOverruns = ovr;
    }
  }
  if (wantSpec) {
    sinceSpec = 0;
    sendSpectrum();
  }
}

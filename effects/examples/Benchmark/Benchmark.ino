// Benchmark - how long every effect takes per LED frame on the Teensy 4.1, with the audio analysis
// it would run alongside. No audio board needed: a synthetic hard-dance track (150 BPM kicks, a
// rolling bassline, off-beat hats) is generated on the board and pushed through the same FFT and
// band processing as Visualizer.ino, then through lc::Show on the real two clocks (audio 86/s,
// LED frames 258/s). Whether the kicks are detected well is not the point; the math all runs.
//
// Flash (replaces the Visualizer sketch until you reflash it):
//   arduino-cli compile --upload --fqbn teensy:avr:teensy41 --library effects effects/examples/Benchmark
// Then open the serial port and send any character; tools/benchmark.py does both and saves the log.
//
// Not timed: generating the synthetic audio (the ADC interrupt does that on the real board) and
// sending the LED data out (needs strips attached).

#include <LightCeilingEffects.h>
#include <arm_math.h>
#include <arm_const_structs.h>
#include <algorithm>

// ---- Visualizer.ino's constants and band processing, default params and calibration ----
// Keep in step with Visualizer.ino (copied, since sketches can't share code).
const uint32_t TIMER_TICKS = 544;
const float FS = 24000000.0f / TIMER_TICKS;
const uint16_t N = 2048;
const uint16_t BINS = N / 2;
const uint16_t HOP = 512;
const float FULL_SCALE = 2048.0f;
const uint8_t NUM_BANDS = 32;
const float F_LOW = 40.0f;
const float F_HIGH = 16000.0f;
const float RANGE_DB = 30.0f, ATTACK_MS = 10.0f, RELEASE_MS = 120.0f, GAMMA = 1.5f, NORM = 0.0f, NORM_TIME_S = 4.0f;
const float HEADROOM_DB = 3.0f;
const float REF_MIN_DB = -40.0f;
const float REF_DECAY_DB_PER_S = 6.0f;
const float GATE = 2.0f;
const float NORM_MAX_BOOST_DB = 15.0f;
const float DEFAULT_NOISE_COUNTS = 6.0f;
const float DT = HOP / FS;
const float NORM_SILENCE_DECAY = pow(10.0f, -20.0f * DT / 10.0f);
const float BELOW_DISPLAY_DB = 6.0f;
const float POWER_SCALE = 1.0f / (0.09375f * N * N * FULL_SCALE * FULL_SCALE);

const uint32_t RING = 4096;
uint16_t ringL[RING], ringR[RING];
uint32_t head = 0;

float window[N];
float cplx[2 * N];
float binPower[BINS];
uint16_t frameL[N], frameR[N];
uint16_t bandEdge[NUM_BANDS + 1];
float floorP[2][NUM_BANDS];
float bandPower[2][NUM_BANDS];
float levelDb[2][NUM_BANDS];
uint8_t bandOut[2][NUM_BANDS];
float refDb = REF_MIN_DB;
float attackA, releaseA, normA;
float bandAvgP[NUM_BANDS];
float normOffsetDb[NUM_BANDS];
float normShiftDb = 0;

void setupBands() {
  for (uint8_t i = 0; i <= NUM_BANDS; i++) {
    float f = F_LOW * pow(F_HIGH / F_LOW, (float)i / NUM_BANDS);
    uint16_t b = (uint16_t)lround(f * N / FS);
    if (i > 0 && b <= bandEdge[i - 1]) b = bandEdge[i - 1] + 1;
    bandEdge[i] = min(b, (uint16_t)BINS);
  }
  float perBin = 4.0f * DEFAULT_NOISE_COUNTS * DEFAULT_NOISE_COUNTS / (N * FULL_SCALE * FULL_SCALE);
  for (int c = 0; c < 2; c++)
    for (int b = 0; b < NUM_BANDS; b++) floorP[c][b] = perBin * (bandEdge[b + 1] - bandEdge[b]);
  attackA = 1.0f - exp(-DT * 1000.0f / ATTACK_MS);
  releaseA = 1.0f - exp(-DT * 1000.0f / RELEASE_MS);
  normA = 1.0f - exp(-DT / NORM_TIME_S);
  for (int c = 0; c < 2; c++)
    for (uint8_t b = 0; b < NUM_BANDS; b++) levelDb[c][b] = REF_MIN_DB - 80.0f;
}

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

void updateNormalization(const float gatedP[2][NUM_BANDS]) {
  float contentP = 0, totalGateP = 0;
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    contentP += gatedP[0][b] + gatedP[1][b];
    totalGateP += GATE * (floorP[0][b] + floorP[1][b]);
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
    float gateP = 0.5f * GATE * (floorP[0][b] + floorP[1][b]);
    hasContent[b] = bandAvgP[b] > gateP;
    avgDb[b] = 10.0f * log10(max(bandAvgP[b], gateP));
    sumDb += avgDb[b];
  }
  float meanDb = sumDb / NUM_BANDS;
  int loudest = -1;
  for (uint8_t b = 0; b < NUM_BANDS; b++) {
    normOffsetDb[b] = NORM * min(meanDb - avgDb[b], NORM_MAX_BOOST_DB);
    if (hasContent[b] && (loudest < 0 || avgDb[b] > avgDb[loudest])) loudest = b;
  }
  normShiftDb = loudest >= 0 ? normOffsetDb[loudest] : 0.0f;
}

void processFrame() {
  float gatedP[2][NUM_BANDS];
  for (int c = 0; c < 2; c++)
    for (uint8_t b = 0; b < NUM_BANDS; b++) gatedP[c][b] = max(bandPower[c][b] - GATE * floorP[c][b], 0.0f);
  updateNormalization(gatedP);
  float floorDb = refDb + HEADROOM_DB - RANGE_DB - BELOW_DISPLAY_DB;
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
  float refMin = REF_MIN_DB + min(normShiftDb, 0.0f);
  if (refDb < refMin) refDb = refMin;
  float bottom = refDb + HEADROOM_DB - RANGE_DB;
  for (int c = 0; c < 2; c++) {
    for (uint8_t b = 0; b < NUM_BANDS; b++) {
      float v = constrain((levelDb[c][b] - bottom) / RANGE_DB, 0.0f, 1.0f);
      if (GAMMA != 1.0f) v = pow(v, GAMMA);
      bandOut[c][b] = (uint8_t)(v * 255.0f + 0.5f);
    }
  }
}

// ---- Synthetic hard dance, as 12-bit ADC counts (what the ISR would have filled in) ----
const float BPM = 150.0f;
uint32_t noiseState = 0x12345678;
float hatHp[2];

float noise() {
  noiseState ^= noiseState << 13;
  noiseState ^= noiseState >> 17;
  noiseState ^= noiseState << 5;
  return (noiseState >> 8) * (2.0f / 16777216.0f) - 1.0f;
}

void generateSample() {
  const double t = head / (double)FS;
  const double beatLen = 60.0 / BPM;
  const double beats = t / beatLen;
  const float inBeat = (float)((beats - floor(beats)) * beatLen);  // seconds since the kick
  const float offBeat = inBeat >= beatLen / 2 ? inBeat - (float)beatLen / 2 : inBeat + (float)beatLen / 2;
  const float bars = (float)(beats / 4.0);
  const float inBar = bars - floor(bars);

  // Kick: pitch drops 150 -> 50 Hz, phase is the integral of the sweep.
  const float kickPhase = 2.0f * PI * (50.0f * inBeat + 100.0f * 0.03f * (1.0f - exp(-inBeat / 0.03f)));
  const float kick = sin(kickPhase) * exp(-inBeat / 0.15f);
  // Rolling bass: slides 45 -> 90 Hz over each bar, ducked under the kick.
  const float bassHz = 45.0f + 45.0f * inBar;
  const float bass = sin(2.0f * PI * bassHz * (float)t) * (1.0f - exp(-inBeat / 0.08f));
  // Off-beat hats: high-passed noise bursts, different per channel.
  const float hatEnv = exp(-offBeat / 0.03f);
  float sample[2];
  for (int c = 0; c < 2; c++) {
    const float n = noise();
    const float hat = (n - hatHp[c]) * hatEnv;
    hatHp[c] = n;
    sample[c] = 2048.0f + 1100.0f * kick + 450.0f * bass + 200.0f * hat + 3.0f * noise();
  }
  ringL[head & (RING - 1)] = (uint16_t)constrain((int)sample[0], 0, 4095);
  ringR[head & (RING - 1)] = (uint16_t)constrain((int)sample[1], 0, 4095);
  head++;
}

// ---- Timing ----
// The cycle counter: sub-microsecond resolution (Teensy 4 enables it for micros()).
static inline uint32_t cycles() { return ARM_DWT_CYCCNT; }
static inline float cyclesToUs(uint32_t c) { return c * (1e6f / F_CPU_ACTUAL); }

struct Stat {
  double sum = 0;
  float max = 0;
  uint32_t count = 0;
  void add(float us) {
    sum += us;
    if (us > max) max = us;
    count++;
  }
  float avg() const { return count ? (float)(sum / count) : 0; }
};

const float LED_RATE = 258.0f;  // the default layout's data limit (5 outputs, 120 LEDs each)
const float RUN_S = 12.0f;      // per effect
const float TRIGGER_DOWN_S = 4.0f, TRIGGER_UP_S = 7.0f;  // held, so Build & drop builds then drops
const float TAP_S = 9.0f;
const uint32_t MAX_FRAMES = 3200;

lc::Show show;
lc::AudioFrame audio;
std::vector<uint8_t> bytes;
float renderUs[MAX_FRAMES];
uint32_t nextAudioEnd = N;  // sample index where the next audio frame ends
double simTime = 0;         // continues across effects, so the audio stream is seamless
Stat dspStat, pushStat;

// Generates audio up to `t` and runs every audio frame that ends by then. Returns the µs spent in
// the DSP and analyzer this LED frame (0 if no audio frame was due).
float audioUpTo(double t) {
  float spent = 0;
  while (nextAudioEnd / (double)FS <= t) {
    while (head < nextAudioEnd) generateSample();
    uint32_t c0 = cycles();
    snapshot(nextAudioEnd);
    measureBands(frameL, bandPower[0]);
    measureBands(frameR, bandPower[1]);
    processFrame();
    uint32_t c1 = cycles();
    audio.numBands = NUM_BANDS;
    for (uint8_t b = 0; b < NUM_BANDS; b++) {
      audio.left[b] = bandOut[0][b] / 255.0f;
      audio.right[b] = bandOut[1][b] / 255.0f;
    }
    audio.agcRefDb = refDb;
    show.pushAudio(audio, DT);
    uint32_t c2 = cycles();
    dspStat.add(cyclesToUs(c1 - c0));
    pushStat.add(cyclesToUs(c2 - c1));
    spent += cyclesToUs(c2 - c0);
    nextAudioEnd += HOP;
  }
  return spent;
}

void benchmarkLayout(const lc::GridConfig& grid, const char* label) {
  show.setGrid(grid);
  bytes.assign(3 * show.layout().size(), 0);
  const float frameUs = 1e6f / LED_RATE;
  Serial.printf("\n# layout: %s, %u LEDs, %.0f LED frames/s (%.0f us per frame), %.1f s per effect\n", label,
                (unsigned)show.layout().size(), LED_RATE, frameUs, RUN_S);
  Serial.printf("# %-15s %8s %8s %8s %8s %8s %6s %6s %6s\n", "effect", "select", "avg_us", "p99_us", "max_us",
                "worst_us", "load%", "kicks", "onsets");

  // Settle the AGC and analyzer before the first effect is timed.
  for (int f = 0; f < 2 * LED_RATE; f++) {
    simTime += 1.0 / LED_RATE;
    audioUpTo(simTime);
    show.render(simTime, 1.0f / LED_RATE, 1.0f, bytes.data());
  }
  dspStat = Stat();
  pushStat = Stat();

  float worstEffectUs = 0;
  const char* worstName = "";
  for (uint8_t e = 0; e < lc::effectCount(); e++) {
    uint32_t c0 = cycles();
    show.selectEffect(e);
    const float selectUs = cyclesToUs(cycles() - c0);

    const uint32_t frames = min((uint32_t)(RUN_S * LED_RATE), MAX_FRAMES);
    Stat render;
    float worstFrame = 0;  // render plus any audio frames that landed on the same LED frame
    uint32_t kicks = 0, onsets = 0;
    bool held = false;
    const double start = simTime;
    for (uint32_t f = 0; f < frames; f++) {
      simTime += 1.0 / LED_RATE;
      const float local = (float)(simTime - start);
      const bool wantHeld = (local >= TRIGGER_DOWN_S && local < TRIGGER_UP_S) || (local >= TAP_S && local < TAP_S + 0.1f);
      if (wantHeld != held) {
        show.setTrigger(wantHeld, 1.0f);
        held = wantHeld;
      }
      const float audioUs = audioUpTo(simTime);
      uint32_t r0 = cycles();
      show.render(simTime, 1.0f / LED_RATE, 1.0f, bytes.data());
      const float us = cyclesToUs(cycles() - r0);
      renderUs[f] = us;
      render.add(us);
      if (us + audioUs > worstFrame) worstFrame = us + audioUs;
      kicks += show.features().bassHit;
      onsets += show.features().onset;
    }
    if (held) show.setTrigger(false);
    std::sort(renderUs, renderUs + frames);
    const float p99 = renderUs[(frames * 99) / 100];
    // CPU share for render alone, at the LED rate.
    const float load = 100.0f * render.avg() / frameUs;
    Serial.printf("  %-15s %8.0f %8.0f %8.0f %8.0f %8.0f %6.1f %6lu %6lu\n", show.effect()->name(), selectUs,
                  render.avg(), p99, render.max, worstFrame, load, (unsigned long)kicks, (unsigned long)onsets);
    if (render.max > worstEffectUs) {
      worstEffectUs = render.max;
      worstName = show.effect()->name();
    }
  }
  Serial.printf("# audio per frame (86/s): dsp avg %.0f us max %.0f us | analyzer (pushAudio) avg %.0f us max %.0f us\n",
                dspStat.avg(), dspStat.max, pushStat.avg(), pushStat.max);
  Serial.printf("# audio CPU share: %.1f%% | slowest single render: %s %.0f us of %.0f us\n",
                100.0f * (dspStat.avg() + pushStat.avg()) * (FS / HOP) / 1e6f, worstName, worstEffectUs, frameUs);
}

void runAll() {
  Serial.printf("# Benchmark  CPU %lu Hz  effects %u  synthetic %.0f BPM\n", (unsigned long)F_CPU_ACTUAL,
                (unsigned)lc::effectCount(), BPM);
  Serial.println("# select = selectEffect incl. begin(); avg/p99/max = Show::render per LED frame;");
  Serial.println("# worst = slowest LED frame incl. the audio frames due on it; load = avg render / frame period");

  lc::GridConfig demo;  // sim/layouts/default.json
  demo.stripCount = 10;
  demo.ledsPerStrip = 60;
  demo.pitchCm = 100.0f / 30.0f;
  demo.spacingCm = 30.5f;
  demo.axis = lc::StripAxis::Vertical;
  demo.outputs = 5;
  benchmarkLayout(demo, "default (10 x 2 m at 30/m)");

  lc::GridConfig big = demo;  // headroom check: twice the LEDs at the same frame rate
  big.stripCount = 20;
  big.outputs = 10;
  benchmarkLayout(big, "double (20 x 2 m at 30/m)");
  Serial.println("# done");
}

void setup() {
  Serial.begin(115200);
  for (uint32_t i = 0; i < N; i++) window[i] = 0.5f * (1.0f - cos(2.0f * PI * i / (N - 1)));
  setupBands();
}

elapsedMillis sincePrompt;

void loop() {
  if (Serial.available()) {
    while (Serial.available()) Serial.read();
    runAll();
  }
  if (sincePrompt > 2000) {
    sincePrompt = 0;
    Serial.println("# ready: send any character to run");
  }
}

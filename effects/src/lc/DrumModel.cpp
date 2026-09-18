#include "DrumModel.h"

#include "DrumModelData.h"

namespace lc {

namespace {

using drum_model_data::Node;

constexpr int kLags[4] = {1, 2, 4, 8};
constexpr int kRuns[9][2] = {{0, 3}, {3, 5}, {0, 8}, {8, 16}, {16, 24}, {18, 26}, {24, 32}, {27, 31}, {0, 32}};
constexpr float kSlowS = 1.0f;

static_assert(drum_model_data::kFeatureCount == 5 * 32 + 9 * 3 + 9 + 9, "feature layout changed: re-export");

float sigmoid(float x) { return 1.0f / (1.0f + std::exp(-x)); }

float score(const Node* nodes, const uint16_t* trees, int treeCount, float baseline, const float* x) {
  float sum = baseline;
  for (int t = 0; t < treeCount; t++) {
    const Node* n = nodes + trees[t];
    while (n->left != 0) n = nodes + (x[n->feature] <= n->value ? n->left : n->right);
    sum += n->value;
  }
  return sum;
}

}  // namespace

void DrumModel::reset() {
  newest_ = frames_ = 0;
  slowStarted_ = false;
  kickProb = snareProb = hatProb = 0;
  for (auto& frame : history_)
    for (float& v : frame) v = 0;
}

void DrumModel::update(const float* levels, float dtS) {
  newest_ = (newest_ + 1) % kHistory;
  for (int b = 0; b < kBands; b++) history_[newest_][b] = levels[b];
  if (frames_ < kHistory) frames_++;
  computeFeatures(dtS);
  using namespace drum_model_data;
  kickProb = sigmoid(score(kKickNodes, kKickTrees, sizeof(kKickTrees) / sizeof(kKickTrees[0]), kKickBaseline, features_));
  snareProb = sigmoid(score(kSnareNodes, kSnareTrees, sizeof(kSnareTrees) / sizeof(kSnareTrees[0]), kSnareBaseline, features_));
  hatProb = sigmoid(score(kHatNodes, kHatTrees, sizeof(kHatTrees) / sizeof(kHatTrees[0]), kHatBaseline, features_));
}

// The same numbers, in the same order, as detector_lab.features() in Python.
void DrumModel::computeFeatures(float dtS) {
  const float* now = history_[newest_];
  float* f = features_;
  for (int b = 0; b < kBands; b++) *f++ = now[b];
  float rise[4][kBands];
  for (int i = 0; i < 4; i++) {
    const int lag = kLags[i];
    const float* past = history_[(newest_ + kHistory - lag) % kHistory];
    for (int b = 0; b < kBands; b++) {
      const float d = frames_ > lag ? now[b] - past[b] : 0.0f;  // no history yet: no change
      *f++ = d;
      rise[i][b] = d > 0 ? d : 0.0f;
    }
  }
  for (const auto& run : kRuns) {
    for (int i = 0; i < 3; i++) {
      float sum = 0;
      for (int b = run[0]; b < run[1]; b++) sum += rise[i][b];
      *f++ = sum / (run[1] - run[0]);
    }
  }
  float groups[9];
  for (int r = 0; r < 9; r++) {
    float sum = 0;
    for (int b = kRuns[r][0]; b < kRuns[r][1]; b++) sum += now[b];
    groups[r] = sum / (kRuns[r][1] - kRuns[r][0]);
  }
  const float a = 1.0f - std::exp(-(dtS > 0 ? dtS : 0.0f) / kSlowS);
  for (int r = 0; r < 9; r++) {
    if (!slowStarted_) slow_[r] = groups[r];
    slow_[r] += (groups[r] - slow_[r]) * a;
  }
  slowStarted_ = true;
  for (int r = 0; r < 9; r++) *f++ = groups[r] - slow_[r];
  for (int r = 0; r < 9; r++) *f++ = slow_[r];
}

}  // namespace lc

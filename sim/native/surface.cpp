// Simulator-only drawing helpers (sim/render.py): the per-pixel work of turning LED values into
// the ceiling image, which is too slow in numpy to keep up with the LED frame rate. Not part of
// the effect library; nothing here runs on the Teensy.

#include <algorithm>

#ifdef _WIN32
#define LC_API extern "C" __declspec(dllexport)
#else
#define LC_API extern "C" __attribute__((visibility("default")))
#endif

// Adds each LED's diffuser spot into light (h*w*3 linear floats, zeroed first).
// rgb: n*3 LED values 0-255 (a float average of LED frames); index: n*k flat pixel indices;
// weight: the k kernel weights shared by every LED.
LC_API void lc_surface_splat(const float* rgb, int n, const int* index, const float* weight, int k,
                             int pixels, float* light) {
  std::fill(light, light + 3 * pixels, 0.0f);
  for (int i = 0; i < n; i++) {
    const float r = rgb[3 * i], g = rgb[3 * i + 1], b = rgb[3 * i + 2];
    if (r == 0 && g == 0 && b == 0) continue;
    const int* idx = index + static_cast<long long>(i) * k;
    for (int j = 0; j < k; j++) {
      float* px = light + 3 * idx[j];
      const float wgt = weight[j];
      px[0] += r * wgt;
      px[1] += g * wgt;
      px[2] += b * wgt;
    }
  }
}

// light (pixels*3 linear) * scale -> sRGB bytes, clipping overexposed pixels without shifting hue.
LC_API void lc_surface_tone(const float* light, int pixels, float scale, const unsigned char* lut, int lut_size,
                            unsigned char* out) {
  const float top = static_cast<float>(lut_size - 1);
  for (int p = 0; p < pixels; p++) {
    float r = std::max(light[3 * p] * scale, 0.0f);
    float g = std::max(light[3 * p + 1] * scale, 0.0f);
    float b = std::max(light[3 * p + 2] * scale, 0.0f);
    const float peak = std::max(std::max(std::max(r, g), b), 1.0f);
    const float m = top / peak;
    out[3 * p] = lut[static_cast<int>(r * m)];
    out[3 * p + 1] = lut[static_cast<int>(g * m)];
    out[3 * p + 2] = lut[static_cast<int>(b * m)];
  }
}

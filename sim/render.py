"""Turns LED values into an image of the ceiling as seen from below.

LED values are linear light (PWM duty), so light is accumulated in linear units,
spread by the diffuser model, then converted to sRGB for the monitor.

Diffuser model: each LED is treated as a Lambertian emitter (WS2815's 5050 package
is ~120 degrees). On a flat diffuser at depth d the illuminance at distance r is
    E(r) ~ d^2 / (d^2 + r^2)^2
(half-maximum width ~1.29 d), then blurred by the diffuser material's own scatter.
With no diffuser, LEDs are small bright dots with a faint glow.
"""

import numpy as np

# The d^2/(d^2+r^2)^2 tail beyond 4.5 d holds ~5% of the light; it is dropped and the rest renormalized.
DIFFUSER_TAIL_DEPTHS = 4.5
# Drawing spots directly costs (LEDs x kernel pixels); above this, FFT convolution is faster.
SPLAT_LIMIT = 600_000
LUT_SIZE = 4096


def _fast_len(n):
    """Smallest 2^a 3^b 5^c >= n (FFT-friendly size)."""
    best = 1 << (int(n - 1).bit_length())
    p5 = 1
    while p5 < best:
        p35 = p5
        while p35 < best:
            p = p35
            while p < n:
                p *= 2
            best = min(best, p)
            p35 *= 3
        p5 *= 5
    return best


def srgb_encode(linear):
    linear = np.clip(linear, 0.0, 1.0)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1 / 2.4) - 0.055)


_SRGB_LUT = (srgb_encode(np.linspace(0, 1, LUT_SIZE)) * 255 + 0.5).astype(np.uint8)


def spot_kernel(res, diffuser, depth_cm, blur_cm):
    """One LED's light on a local square grid (odd size, LED at the centre pixel), summing to 1."""
    blur = blur_cm if diffuser else 0.0
    radius = DIFFUSER_TAIL_DEPTHS * depth_cm if diffuser else 5.0
    half = int(np.ceil((radius + 3.0 * blur) / res))  # extra room so the blur doesn't wrap
    d = np.arange(-half, half + 1) * res
    r2 = d[:, None] ** 2 + d[None, :] ** 2
    if diffuser:
        kernel = depth_cm ** 2 / (depth_cm ** 2 + r2) ** 2
    else:
        core = np.exp(-r2 / (2 * 0.3 ** 2))  # the 5 mm LED package
        glow = np.exp(-r2 / (2 * 1.5 ** 2))  # faint halo so bare LEDs read as bright points
        kernel = 0.85 * core / core.sum() + 0.15 * glow / glow.sum()
    kernel[r2 > radius ** 2] = 0
    if blur > 0:  # diffuser material's own scatter; a real, even transfer keeps the kernel centred
        f = np.fft.fftfreq(kernel.shape[0], d=res)
        transfer = np.exp(-2 * (np.pi * blur) ** 2 * (f[:, None] ** 2 + f[None, :] ** 2))
        kernel = np.maximum(np.fft.ifft2(np.fft.fft2(kernel) * transfer).real, 0)
    kernel[r2 > (radius + 3.0 * blur) ** 2] = 0
    return kernel / kernel.sum(), half


class SurfaceRenderer:
    """Draws the ceiling image. With `native` set to a native.Engine the per-pixel work runs in the
    DLL (~10x faster); without one it falls back to numpy."""

    native = None

    def configure(self, xy_cm, pitch_cm, spacing_cm, diffuser, depth_cm, blur_cm):
        res = float(np.clip(depth_cm / 6.0, 0.5, 2.0)) if diffuser else 0.7
        kernel, half = spot_kernel(res, diffuser, depth_cm, blur_cm)

        margin = (half + 2) * res
        x0 = xy_cm[:, 0].min() - margin
        y0 = xy_cm[:, 1].min() - margin
        width = _fast_len(int(np.ceil((xy_cm[:, 0].max() + margin - x0) / res)) + 1)
        height = _fast_len(int(np.ceil((xy_cm[:, 1].max() + margin - y0) / res)) + 1)
        self.shape = (height, width)
        self.rect = (x0, y0, width * res, height * res)  # cm: left, top, width, height
        ix = np.clip(np.round((xy_cm[:, 0] - x0) / res).astype(int), 0, width - 1)
        iy = np.clip(np.round((xy_cm[:, 1] - y0) / res).astype(int), 0, height - 1)
        flat = iy * width + ix

        ky, kx = np.nonzero(kernel)
        self.splat = len(ky) * len(flat) <= SPLAT_LIMIT
        if self.splat:
            # Draw each LED's spot directly; the margin keeps every offset inside the image.
            offsets = (ky - half) * width + (kx - half)
            self.splat_index = np.ascontiguousarray((flat[:, None] + offsets[None, :]).ravel(), np.int32)
            self.splat_weight = np.ascontiguousarray(kernel[ky, kx], np.float32)
        else:
            # Bilinear placement: coarse grids (deep diffusers) would otherwise snap LEDs to
            # uneven pixel spacing and add false ripple.
            fx = (xy_cm[:, 0] - x0) / res
            fy = (xy_cm[:, 1] - y0) / res
            bx, by = np.floor(fx).astype(int), np.floor(fy).astype(int)
            tx, ty = fx - bx, fy - by
            self.bilinear_index = np.concatenate([by * width + bx, by * width + bx + 1,
                                                  (by + 1) * width + bx, (by + 1) * width + bx + 1])
            self.bilinear_weight = np.concatenate([(1 - tx) * (1 - ty), tx * (1 - ty), (1 - tx) * ty, tx * ty])
            wrapped = np.zeros(self.shape)
            wrapped[(ky - half) % height, (kx - half) % width] = kernel[ky, kx]
            self.khat = np.fft.rfft2(wrapped).astype(np.complex64)

        # 1.0 = a perfectly even surface with every LED at full white.
        area_per_led = pitch_cm * (spacing_cm if spacing_cm > 0 else pitch_cm)
        self.norm = res * res / area_per_led
        self._light = np.empty((height, width, 3), np.float32)
        self._image = np.empty((height, width, 3), np.uint8)

    def render(self, rgb, exposure):
        """rgb: (n, 3) LED values 0-255, uint8 or a float average of LED frames -> (H, W, 3) uint8 sRGB image."""
        h, w = self.shape
        light = self._light
        if self.native is not None:
            if self.splat:
                self.native.surface_splat(np.ascontiguousarray(rgb, np.float32), self.splat_index,
                                          self.splat_weight, light)
            else:
                self._fft_light(np.asarray(rgb, np.float32) / 255.0)
                light *= 255.0
            self.native.surface_tone(light, exposure / self.norm / 255.0, _SRGB_LUT, self._image)
            return self._image
        lin = np.asarray(rgb, np.float32) / 255.0
        if self.splat:
            for c in range(3):
                weights = (lin[:, c, None] * self.splat_weight).ravel()
                light[:, :, c] = np.bincount(self.splat_index, weights=weights, minlength=h * w).reshape(h, w)
        else:
            self._fft_light(lin)
        light *= exposure / self.norm
        np.maximum(light, 0, out=light)
        peak = light.max(axis=2, keepdims=True)
        np.maximum(peak, 1.0, out=peak)
        light /= peak  # clip overexposed pixels without shifting their hue
        light *= LUT_SIZE - 1
        return _SRGB_LUT.take(light.astype(np.uint16))

    def _fft_light(self, lin):
        """Deep diffusers: bilinear placement then FFT convolution with the spot, into self._light."""
        h, w = self.shape
        light = self._light
        for c in range(3):
            weights = np.tile(lin[:, c], 4) * self.bilinear_weight
            emit = np.bincount(self.bilinear_index, weights=weights, minlength=h * w).reshape(h, w)
            emit = emit.astype(np.float32)
            light[:, :, c] = np.fft.irfft2(np.fft.rfft2(emit) * self.khat, s=(h, w))

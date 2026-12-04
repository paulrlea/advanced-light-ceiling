"""Compare the shared native spatial sampler with actual rendered LED pixels."""
import numpy as np
import native
import layout


def main():
    dll, warnings = native.build()
    if warnings:
        print(warnings)
    engine = native.Engine(dll)
    try:
        grid = layout.grid_config(layout.load(layout.default_path()))
        engine.set_grid(grid)
        names = [name for name, _ in engine.effects()]
        engine.select_effect(names.index("Rainbow flow"))
        xy, _, _ = engine.led_info()
        points = [(44.1, 44.7), (321.3, 44.2), (43.4, 321.6), (321.8, 321.2)]
        frame = engine.render_frame(1, 0.1, 1).copy()/255
        samples = np.array(engine.sample_colors(points))
        for point, sample in zip(points, samples):
            distance = ((xy-np.array(point))**2).sum(axis=1)
            indices = np.argsort(distance)[:4]
            weights = 1/(1+distance[indices])
            expected = np.average(frame[indices], axis=0, weights=weights)
            assert np.max(np.abs(expected-sample)) < 0.003, (expected, sample)
        assert np.max(np.ptp(samples, axis=0)) > 0.2, "Spatial effect should give different PAR colors"
        # The sampled color is before global brightness; master dimming is applied by DMX once.
        engine.render_frame(1, 0, 0.25)
        assert np.allclose(samples, engine.sample_colors(points), atol=1e-5)
        moved = engine.sample_colors([points[2], points[1], points[0], points[3]])
        assert np.allclose(samples[0], moved[2])
        print("PASS: native nearest-four sampling matches rendered pixels, distinct regions, "
              "position remapping and brightness applied once")
    finally:
        engine.close()


if __name__ == "__main__":
    main()

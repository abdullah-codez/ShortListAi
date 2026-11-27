"""SSIM between two grayscale page images (Wang et al. 2004), numpy only, for visual tests.

Uniform 7x7 windows, the common setting for document images. M2's replica scorer will own the
production version; this is the test-side yardstick for M1-T3's "visually identical" gate.
"""

import numpy as np
import numpy.typing as npt

_C1 = (0.01 * 255) ** 2
_C2 = (0.03 * 255) ** 2
WINDOW = 7


def _box(a: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Mean over every WINDOW x WINDOW window (valid region), via a summed-area table."""
    s = np.pad(a, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    w = WINDOW
    total = s[w:, w:] - s[:-w, w:] - s[w:, :-w] + s[:-w, :-w]
    return np.asarray(total / (w * w), dtype=np.float64)


def ssim(a: npt.NDArray[np.uint8], b: npt.NDArray[np.uint8]) -> float:
    if a.shape != b.shape:
        raise ValueError(f"image sizes differ: {a.shape} vs {b.shape}")
    x, y = a.astype(np.float64), b.astype(np.float64)
    mx, my = _box(x), _box(y)
    vx = _box(x * x) - mx * mx
    vy = _box(y * y) - my * my
    cxy = _box(x * y) - mx * my
    num = (2 * mx * my + _C1) * (2 * cxy + _C2)
    den = (mx * mx + my * my + _C1) * (vx + vy + _C2)
    return float(np.mean(num / den))

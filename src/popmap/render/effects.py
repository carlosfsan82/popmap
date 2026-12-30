"""Glow: a display effect applied after coloring. It never touches the density data."""

import numpy as np
import numpy.typing as npt
from scipy.ndimage import gaussian_filter


def glow(
    rgb: npt.NDArray[np.uint8],
    t: npt.NDArray[np.float32],
    strength: float,
    radius: float,
    threshold: float,
    long_edge: int,
) -> npt.NDArray[np.uint8]:
    """Blur the pixels with t > threshold and screen-blend them back at `strength`.

    The Gaussian sigma is `radius * long_edge` pixels, where `long_edge` is the long
    edge of the whole image (the map frame can be shorter). Strength 0 returns `rgb`.
    """
    if strength == 0:
        return rgb
    a = rgb.astype(np.float32) / 255
    src = a * (t > threshold)[..., None]  # NaN (unpopulated) compares False
    sigma = radius * long_edge
    b = gaussian_filter(src, sigma=(sigma, sigma, 0))
    out = 1 - (1 - a) * (1 - strength * b)
    return np.rint(np.clip(out, 0, 1) * 255).astype(np.uint8)

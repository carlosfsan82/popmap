"""Color stops to an RGB lookup table, interpolated in OKLab (Björn Ottosson's matrices)."""

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

_RGB_TO_LMS = np.array(
    [
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ]
)
_LMS_TO_LAB = np.array(
    [
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ]
)
_LAB_TO_LMS = np.array(
    [
        [1.0, 0.3963377774, 0.2158037573],
        [1.0, -0.1055613458, -0.0638541728],
        [1.0, -0.0894841775, -1.2914855480],
    ]
)
_LMS_TO_RGB = np.array(
    [
        [4.0767416621, -3.3077115913, 0.2309699292],
        [-1.2684380046, 2.6097574011, -0.3413193965],
        [-0.0041960863, -0.7034186147, 1.7076147010],
    ]
)


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    """'#RGB' or '#RRGGBB', any case, to (r, g, b) in 0..255."""
    h = color.removeprefix("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError(f"{color!r} is not a #RGB or #RRGGBB color")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return r, g, b


def srgb_to_oklab(rgb: FloatArray) -> FloatArray:
    """sRGB in 0..1, shape (..., 3), to OKLab."""
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return np.cbrt(linear @ _RGB_TO_LMS.T) @ _LMS_TO_LAB.T


def oklab_to_srgb(lab: FloatArray) -> FloatArray:
    """OKLab, shape (..., 3), to sRGB in 0..1 (unclipped; out-of-gamut values may leave it)."""
    linear = ((lab @ _LAB_TO_LMS.T) ** 3) @ _LMS_TO_RGB.T
    c = np.clip(linear, 0.0, None)
    return np.where(c <= 0.0031308, 12.92 * linear, 1.055 * c ** (1 / 2.4) - 0.055)


def build_lut(stops: Sequence[str], size: int = 4096) -> npt.NDArray[np.uint8]:
    """(size, 3) uint8 table: stops evenly spaced from t=0 to t=1, piecewise linear in OKLab."""
    lab = srgb_to_oklab(np.array([hex_to_rgb(s) for s in stops], dtype=np.float64) / 255)
    at, x = np.linspace(0, 1, len(stops)), np.linspace(0, 1, size)
    lut = np.column_stack([np.interp(x, at, lab[:, i]) for i in range(3)])
    return np.rint(np.clip(oklab_to_srgb(lut), 0, 1) * 255).astype(np.uint8)

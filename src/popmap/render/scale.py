"""Density (people/km²) to a 0..1 value t. Zero pixels are excluded from every statistic."""

from typing import Literal

import numpy as np
import numpy.typing as npt


def scale(
    density: npt.NDArray[np.floating],
    kind: Literal["log", "quantile", "linear"],
    clip: tuple[float, float],
    gamma: float,
) -> npt.NDArray[np.float32]:
    """float32 t in [0, 1] for populated pixels (density > 0), NaN elsewhere.

    `log` and `linear` map the clip percentiles to 0 and 1. `quantile` uses the
    mid-rank among populated pixels (equal densities share a t) and ignores `clip`.
    A degenerate range (one pixel, or high clip <= low clip) gives t = 1.
    """
    populated = density > 0
    t = np.full(density.shape, np.nan, dtype=np.float32)
    v = density[populated].astype(np.float64)
    n = v.size
    if n == 0:
        return t
    if kind == "quantile":
        s = np.sort(v)
        rank = (np.searchsorted(s, v, "left") + np.searchsorted(s, v, "right") - 1) / 2
        u = np.ones_like(v) if n == 1 else rank / (n - 1)
    else:
        if kind == "log":
            v = np.log10(v)
        lo, hi = np.percentile(v, clip)
        u = np.ones_like(v) if hi <= lo or n == 1 else np.clip((v - lo) / (hi - lo), 0.0, 1.0)
    t[populated] = u**gamma
    return t

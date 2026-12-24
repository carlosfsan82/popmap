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
    """float32 t in [0, 1] for populated pixels (density > 0), NaN elsewhere."""
    if kind != "log":
        raise NotImplementedError(f"scale {kind!r} arrives in task 3.7")
    populated = density > 0
    t = np.full(density.shape, np.nan, dtype=np.float32)
    v = np.log10(density[populated].astype(np.float64))
    if v.size == 0:
        return t
    lo, hi = np.percentile(v, clip)
    s = np.ones_like(v) if hi <= lo or v.size == 1 else np.clip((v - lo) / (hi - lo), 0.0, 1.0)
    t[populated] = s**gamma
    return t

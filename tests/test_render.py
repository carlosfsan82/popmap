"""Background means zero, scales are monotonic, rendering is deterministic."""

import io

import numpy as np
import pytest

from popmap.geo.rasterize import DensityGrid
from popmap.render.colormap import hex_to_rgb
from popmap.render.compose import render
from popmap.render.scale import scale
from popmap.render.typography import TitleText
from popmap.styles.store import load_builtin

MINT = load_builtin("mint")


def tiny_grid() -> DensityGrid:
    """20×30 map frame on a 30×21 canvas (2 px band, 1 px margin): a 5-decade ramp, with holes."""
    density = np.zeros((20, 30), dtype=np.float32)
    density[2:18, 3:27] = np.geomspace(0.5, 50_000, 16 * 24).reshape(16, 24)
    density[::3, ::4] = 0
    return DensityGrid(
        density=density,
        crs_wkt="",
        transform=(1.0, 0.0, 0.0, 0.0, -1.0, 0.0),
        pixel_size_m=1.0,
        canvas=(30, 21),
        orientation="custom",
        title_band=True,
        method="aggregate",
        hexagon_width_px=1.0,
        total_population=0.0,
        dropped=(),
        outside_frame_population=0.0,
        datasets=(),
    )


def png_bytes(grid: DensityGrid) -> bytes:
    buf = io.BytesIO()
    text = TitleText("TEST SQUARE", "Data: Kontur Population")
    render(grid, MINT, text, None).save(buf, format="PNG", compress_level=6)
    return buf.getvalue()


def test_background_iff_zero():
    grid = tiny_grid()
    img = np.asarray(render(grid, MINT, TitleText(None, ""), None))  # no text over the map
    frame = img[img.shape[0] - grid.density.shape[0] :]
    is_background = (frame == hex_to_rgb(MINT.background)).all(axis=-1)
    assert (is_background == (grid.density == 0)).all()


@pytest.mark.parametrize("kind", ["log", "quantile", "linear"])
def test_scale_monotonic(kind):
    density = np.concatenate([[0.0], np.geomspace(0.01, 1e5, 400), [3.0, 3.0, 1e5]])
    density = density[np.argsort(np.sin(np.arange(density.size)))]  # fixed shuffle
    order = np.argsort(density, kind="stable")
    for gamma in (0.5, 1.0, 2.0):
        t = scale(density, kind, (1.0, 99.8), gamma)[order]
        assert np.isnan(t[0]) and np.isfinite(t[1:]).all()
        assert (np.diff(t[1:]) >= 0).all()
        assert t[1] == 0 and t[-1] == t[-2] <= 1  # tied densities share t
        assert t[-1] == 1 or kind == "quantile"  # quantile mid-ranks the tied top pair


def test_render_deterministic():
    assert png_bytes(tiny_grid()) == png_bytes(tiny_grid())

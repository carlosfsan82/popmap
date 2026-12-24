"""Population is conserved in both rasterization cases, and empty pixels are exactly zero."""

import numpy as np
import pyproj
import pytest
import shapely
from rasterio.features import geometry_mask

from conftest import footprints, shrink
from popmap.geo.parts import select
from popmap.geo.rasterize import build_grid


def drawn_population(grid):  # LAEA frame: every pixel's ground area is pixel_size²
    return float(grid.density.sum(dtype="float64")) * (grid.pixel_size_m / 1000) ** 2


def test_conservation_aggregate(region, cells, laea_frame):
    grid = build_grid(select(region, cells, all_parts=False), laea_frame(3000))
    assert grid.method == "aggregate"
    assert grid.outside_frame_population == 0
    assert drawn_population(grid) == pytest.approx(cells.population.sum(), rel=0.005)


def test_conservation_footprint(region, cells, laea_frame):
    tiny = shrink(footprints(cells), 0)  # covers no pixel center; falls back to its center pixel
    grid = build_grid(select(region, cells, all_parts=False), laea_frame(100), tiny)
    assert grid.method == "footprint"
    assert grid.outside_frame_population == 0
    assert drawn_population(grid) == pytest.approx(cells.population.sum(), rel=0.005)


def test_unpopulated_pixels_are_zero(region, cells, laea_frame):
    frame = laea_frame(100)
    outlines, outlines_crs = footprints(cells)
    grid = build_grid(select(region, cells, all_parts=False), frame, (outlines, outlines_crs))
    to_frame = pyproj.Transformer.from_crs(outlines_crs, frame.crs, always_xy=True)
    shapes = shapely.transform(outlines, lambda xy: np.column_stack(to_frame.transform(*xy.T)))
    touched = geometry_mask(
        shapes, out_shape=frame.grid_shape, transform=frame.transform, all_touched=True, invert=True
    )
    assert (grid.density[~touched] == 0).all()
    assert (grid.density[touched] >= 0).all() and (grid.density > 0).any()

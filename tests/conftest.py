"""Synthetic fixtures built in code: real H3 cells, a square region, a fake source, a frame."""

from collections.abc import Callable, Sequence

import h3
import numpy as np
import pyproj
import pytest
from affine import Affine
from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon, box

from popmap.geo.rasterize import Frame
from popmap.population.base import DatasetInfo, PopulationCells
from popmap.regions.model import Region

LAT, LON = 45.0, 10.0  # mid-latitude, so Web Mercator footprints must be reprojected properly
HALF_EXTENT_M = 13_000  # the frame covers ±13 km around the center
DATASET = DatasetInfo("Fake Population", "XX", "2026-12-01", "CC0", "https://example.invalid")


def make_cells() -> PopulationCells:
    """37 cells in a disk around (LAT, LON) plus 3 isolated cells about 4-6 km away."""
    disk = h3.grid_disk(h3.latlng_to_cell(LAT, LON, 8), 3)
    isolated = [
        h3.latlng_to_cell(lat, lon, 8) for lat, lon in [(45.05, 10.0), (44.95, 10.05), (45.0, 9.93)]
    ]
    ids = sorted(set(disk) | set(isolated))
    lat, lon = np.array([h3.cell_to_latlng(c) for c in ids]).T
    return PopulationCells(
        ids=np.array(ids, dtype="S15"),
        lon=lon,
        lat=lat,
        population=np.arange(1, len(ids) + 1, dtype=np.float64) * 10.0,
        mean_cell_area_km2=float(np.mean([h3.cell_area(c, unit="km^2") for c in ids])),
        datasets=(DATASET,),
    )


def footprints(cells: PopulationCells) -> tuple[np.ndarray, str]:
    """Hexagon outlines in EPSG:3857, in cells.ids order, as the Kontur files store them."""
    to_3857 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    outlines = [
        Polygon([to_3857.transform(lon, lat) for lat, lon in h3.cell_to_boundary(c.decode())])
        for c in cells.ids
    ]
    return np.array(outlines, dtype=object), "EPSG:3857"


@pytest.fixture
def cells() -> PopulationCells:
    return make_cells()


@pytest.fixture
def region() -> Region:
    return Region(
        name="Test Square",
        kind="geojson",  # the Part Rule is skipped
        geometry=MultiPolygon([box(9.85, 44.9, 10.15, 45.1)]),
        identity="geojson:test",
        countries=("XX",),
        boundary_source="test",
        boundary_license="CC0",
        boundary_credit=None,
        show_default_title=True,
        slug="test-square",
    )


class FakeSource:
    """A PopulationSource that returns the synthetic cells."""

    def __init__(self, cells: PopulationCells | None = None) -> None:
        self.cells = cells if cells is not None else make_cells()

    def releases(self, countries: Sequence[str]) -> tuple[DatasetInfo, ...]:
        return (DATASET,)

    def estimate_rows(self, region: Region) -> int:
        return len(self.cells.ids)

    def load(self, region: Region) -> PopulationCells:
        return self.cells

    def footprints(self, cells: PopulationCells) -> tuple[np.ndarray, str]:
        return footprints(cells)


@pytest.fixture
def laea_frame() -> Callable[[float], Frame]:
    """Frame in Lambert azimuthal equal-area, so every pixel's ground area is pixel_size²."""

    def make(pixel_size: float) -> Frame:
        crs = pyproj.CRS(f"+proj=laea +lat_0={LAT} +lon_0={LON} +datum=WGS84 +units=m")
        n = int(np.ceil(2 * HALF_EXTENT_M / pixel_size))
        return Frame(
            crs=crs,
            canvas=(n, n),
            orientation="custom",
            title_band=False,
            grid_shape=(n, n),
            transform=Affine(pixel_size, 0, -HALF_EXTENT_M, 0, -pixel_size, HALF_EXTENT_M),
            pixel_size_m=pixel_size,
        )

    return make


def shrink(outlines: tuple[np.ndarray, str], index: int) -> tuple[np.ndarray, str]:
    """Copy of `outlines` with one shrunk to about 1 m across, so it covers no pixel."""
    shapes = outlines[0].copy()
    shapes[index] = affinity.scale(shapes[index], 1e-3, 1e-3, origin="centroid")
    return shapes, outlines[1]

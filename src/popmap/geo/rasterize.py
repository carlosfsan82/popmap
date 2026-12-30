"""Frame the region on the canvas, then turn cells into a DensityGrid."""

import logging
import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt
import pyproj
import shapely
from affine import Affine
from rasterio.features import rasterize
from shapely.geometry import MultiPolygon

from popmap.errors import MemoryBudgetError
from popmap.geo.parts import DroppedCluster, Selection
from popmap.population.base import DatasetInfo
from popmap.settings import (
    BYTES_PER_PIXEL,
    BYTES_PER_ROW,
    FOOTPRINT_BYTES_PER_ROW,
    HEX_VISIBLE_PX,
    LANDSCAPE_RATIO,
    LANDSCAPE_SIZE,
    MARGIN_FRACTION,
    MEMORY_BUDGET_BYTES,
    PORTRAIT_SIZE,
    PREVIEW_DIVISOR,
    TITLE_BAND_FRACTION,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Frame:
    crs: pyproj.CRS
    canvas: tuple[int, int]  # (W, H)
    orientation: Literal["portrait", "landscape", "custom"]
    title_band: bool
    grid_shape: tuple[int, int]  # (rows, cols) = (H - band + margin, W), or (H, W) with no band
    transform: Affine  # map frame pixel -> projected metres, north up
    pixel_size_m: float


def build_frame(
    geom: MultiPolygon,
    crs: pyproj.CRS,
    *,
    orientation: Literal["auto", "portrait", "landscape"] = "auto",
    size: tuple[int, int] | None = None,
    preview: bool = False,
    title_band: bool = True,
) -> Frame:
    """Fit the projected bounds of `geom` (the kept Parts, EPSG:4326) into the map area.

    `size` (W, H) overrides `orientation`. With a title band the frame is H - band + margin
    rows tall, so the map area (the frame minus margin on every side) ends right at the band.
    The frame is symmetric, so the title's position does not change the grid.
    """
    to_crs = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    projected = shapely.transform(geom, lambda xy: np.column_stack(to_crs.transform(*xy.T)))
    minx, miny, maxx, maxy = projected.bounds
    bw, bh = maxx - minx, maxy - miny

    kind: Literal["portrait", "landscape", "custom"]
    if size is not None:
        kind, (w, h) = "custom", size
    else:
        landscape = orientation == "landscape" or (
            orientation == "auto" and bw > LANDSCAPE_RATIO * bh
        )
        kind = "landscape" if landscape else "portrait"
        w, h = LANDSCAPE_SIZE if landscape else PORTRAIT_SIZE
    if preview:
        w, h = w // PREVIEW_DIVISOR, h // PREVIEW_DIVISOR

    margin = round(MARGIN_FRACTION * min(w, h))
    band = round(TITLE_BAND_FRACTION * h) if title_band else 0
    rows = h - band + margin if band else h
    pixel = max(bw / (w - 2 * margin), bh / (rows - 2 * margin))
    # Bounds centered in the map area, which is centered in the frame.
    x0 = (minx + maxx) / 2 - w / 2 * pixel
    y0 = (miny + maxy) / 2 + rows / 2 * pixel
    return Frame(
        crs=crs,
        canvas=(w, h),
        orientation=kind,
        title_band=title_band,
        grid_shape=(rows, w),
        transform=Affine(pixel, 0, x0, 0, -pixel, y0),
        pixel_size_m=pixel,
    )


@dataclass(frozen=True)
class DensityGrid:
    density: npt.NDArray[np.float32]  # (rows, cols), people/km², exactly 0 = unpopulated
    crs_wkt: str
    transform: tuple[float, float, float, float, float, float]
    pixel_size_m: float
    canvas: tuple[int, int]
    orientation: str
    title_band: bool
    method: Literal["footprint", "aggregate"]
    hexagon_width_px: float
    total_population: float  # population drawn
    dropped: tuple[DroppedCluster, ...]
    outside_frame_population: float
    datasets: tuple[DatasetInfo, ...]


def check_memory(rows: int, canvas: tuple[int, int], *, footprint: bool = False) -> int:
    """Estimated peak bytes for `rows` cells on a W×H canvas. Raises above the budget.

    With `footprint`, the outlines of the `rows` kept cells dominate and the canvas does not.
    """
    if footprint:
        peak = rows * FOOTPRINT_BYTES_PER_ROW
    else:
        peak = rows * BYTES_PER_ROW + canvas[0] * canvas[1] * BYTES_PER_PIXEL
    if peak > MEMORY_BUDGET_BYTES:
        raise MemoryBudgetError(
            f"This render needs about {peak / 1e9:.1f} GB of memory, "
            f"above the {MEMORY_BUDGET_BYTES / 1e9:.0f} GB limit.",
            "Use --preview or a smaller --width/--height.",
        )
    return peak


def uses_footprints(frame: Frame, mean_cell_area_km2: float) -> bool:
    """True when the center pixel of the frame is smaller on the ground than a cell."""
    rows, cols = frame.grid_shape
    center_px = np.array([rows // 2 * cols + cols // 2])
    return bool(_ground_area_km2(center_px, frame)[0] < mean_cell_area_km2)


def build_grid(
    selection: Selection,
    frame: Frame,
    footprints: tuple[npt.NDArray[np.object_], str] | None = None,
) -> DensityGrid:
    """People per km² of true ground area on the map frame. Never smoothed.

    `footprints` is (outlines in selection.cells order, their CRS). It is used only in the
    footprint case, where it is required.
    """
    cells = selection.cells
    rows, cols = frame.grid_shape
    to_frame = pyproj.Transformer.from_crs("EPSG:4326", frame.crs, always_xy=True)
    x, y = to_frame.transform(cells.lon, cells.lat)
    col, row = (np.floor(v).astype(np.int64) for v in ~frame.transform @ (x, y))
    inside = (col >= 0) & (col < cols) & (row >= 0) & (row < rows)
    flat = row[inside] * cols + col[inside]
    pop = cells.population[inside]
    if outside := float(cells.population[~inside].sum()):
        log.warning(
            "Left out %s people whose hexagons lie outside the map frame", f"{outside:,.0f}"
        )

    hex_px = math.sqrt(2 * cells.mean_cell_area_km2 / math.sqrt(3)) * 1000 / frame.pixel_size_m
    if hex_px >= HEX_VISIBLE_PX:
        log.warning("Hexagons are about %.0f px wide and will be clearly visible", hex_px)

    density = np.zeros(rows * cols)
    footprint = uses_footprints(frame, cells.mean_cell_area_km2)
    if footprint and len(pop):
        if footprints is None:
            raise ValueError("The footprint case needs the cell outlines")
        log.info("Rasterizing %d hexagon footprints", len(pop))
        outlines, outlines_crs = footprints
        to_frame_m = pyproj.Transformer.from_crs(outlines_crs, frame.crs, always_xy=True)
        shapes = shapely.transform(
            outlines[inside], lambda xy: np.column_stack(to_frame_m.transform(*xy.T))
        )
        # Labels follow the sorted cell ids, so a pixel shared by two footprints always goes
        # to the same cell.
        # ponytail: rasterio iterates shapes in Python (~10 µs each); fine to a few million
        # cells; upgrade path is GDAL rasterize straight from the GeoPackage.
        labels = rasterize(
            zip(shapes, range(1, len(pop) + 1), strict=True),
            out_shape=(rows, cols),
            transform=frame.transform,
            fill=0,
            all_touched=False,
            dtype="int32",
        ).ravel()
        covered = np.flatnonzero(labels)
        label = labels[covered]
        area = np.bincount(label, weights=_ground_area_km2(covered, frame), minlength=len(pop) + 1)
        density[covered] = pop[label - 1] / area[label]
        # A cell too small to cover any pixel center goes to the pixel holding its center.
        missed = area[1:] == 0
        flat, pop = flat[missed], pop[missed]
    if len(pop):
        pop_px = np.bincount(flat, weights=pop, minlength=rows * cols)
        hit = np.flatnonzero(pop_px)
        density[hit] += pop_px[hit] / _ground_area_km2(hit, frame)

    t = frame.transform
    return DensityGrid(
        density=density.reshape(rows, cols).astype(np.float32),
        crs_wkt=frame.crs.to_wkt(),
        transform=(t.a, t.b, t.c, t.d, t.e, t.f),
        pixel_size_m=frame.pixel_size_m,
        canvas=frame.canvas,
        orientation=frame.orientation,
        title_band=frame.title_band,
        method="footprint" if footprint else "aggregate",
        hexagon_width_px=hex_px,
        total_population=float(cells.population[inside].sum()),
        dropped=selection.dropped,
        outside_frame_population=outside,
        datasets=cells.datasets,
    )


def _ground_area_km2(flat: npt.NDArray[np.int64], frame: Frame) -> npt.NDArray[np.float64]:
    """True ground area of the given flat pixel indices: pixel_size² / areal scale."""
    row, col = np.divmod(flat, frame.grid_shape[1])
    t = frame.transform  # north up, no rotation
    x, y = t.c + (col + 0.5) * t.a, t.f + (row + 0.5) * t.e
    lon, lat = pyproj.Transformer.from_crs(frame.crs, "EPSG:4326", always_xy=True).transform(x, y)
    scale = pyproj.Proj(frame.crs).get_factors(lon, lat).areal_scale
    return frame.pixel_size_m**2 / np.asarray(scale) / 1e6

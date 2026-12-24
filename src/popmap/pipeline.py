"""Orchestrates region → data → grid → image. The only module that knows the stage order."""

import dataclasses
import json
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL.PngImagePlugin import PngInfo

from popmap import __version__
from popmap.cache import Cache, default_cache
from popmap.errors import EmptyRegionError, RegionOptionError
from popmap.geo import parts
from popmap.geo.projection import choose_crs
from popmap.geo.rasterize import build_frame, build_grid, check_memory, uses_footprints
from popmap.population import default_source
from popmap.population.base import DatasetInfo, PopulationSource
from popmap.regions.model import Region, RegionRequest, slugify
from popmap.regions.resolver import resolve
from popmap.render import compose
from popmap.render.typography import TitleText, credit_text
from popmap.settings import PORTRAIT_SIZE, PREVIEW_DIVISOR

log = logging.getLogger(__name__)

KONTUR_NOTE = (
    "Modeled grid derived from census, settlement and building data; not raw census counts."
)


@dataclass(frozen=True)
class CanvasRequest:
    orientation: Literal["auto", "portrait", "landscape"] = "auto"
    width: int | None = None
    height: int | None = None
    preview: bool = False

    def __post_init__(self) -> None:
        if (self.width is None) != (self.height is None):
            raise RegionOptionError(
                "--width and --height must be given together.",
                "Give both, e.g. --width 6000 --height 4000, or neither.",
            )

    @property
    def size(self) -> tuple[int, int] | None:
        """(W, H) when both are given, else None."""
        return None if self.width is None or self.height is None else (self.width, self.height)


@dataclass(frozen=True)
class RenderRequest:
    # Style, overrides, font, and --save-style join in Phase 3.
    region: RegionRequest
    canvas: CanvasRequest = CanvasRequest()
    crs: str | None = None
    title: str | None = None  # --title; default is the region's name
    out: Path | None = None


@dataclass(frozen=True)
class RenderResult:
    png_path: Path
    sidecar_path: Path
    total_population: float


def render(
    req: RenderRequest, *, source: PopulationSource | None = None, cache: Cache | None = None
) -> RenderResult:
    cache = cache or default_cache()
    log.info("Resolving region")
    region = resolve(req.region)
    return render_region(region, req, source=source or default_source(cache), cache=cache)


def render_region(
    region: Region, req: RenderRequest, *, source: PopulationSource, cache: Cache
) -> RenderResult:
    """Load → select → grid → render → write, for an already resolved region.

    `cache` will hold the density grid (task 3.10); nothing uses it yet.
    """
    style = compose.MINT
    canvas = req.canvas
    if region.kind == "bbox" and req.title:  # a box has no name of its own; --title names it
        region = dataclasses.replace(region, name=req.title, slug=slugify(req.title) or "bbox")
    # Before framing, `auto` has no orientation yet; both default sizes have the same pixel count.
    w, h = canvas.size or PORTRAIT_SIZE
    if canvas.preview:
        w, h = w // PREVIEW_DIVISOR, h // PREVIEW_DIVISOR
    check_memory(source.estimate_rows(region), (w, h))

    log.info("Loading population for %s", region.name)
    cells = source.load(region)
    log.info("Selecting parts")
    selection = parts.select(region, cells, all_parts=req.region.all_parts)
    if not len(selection.cells.population):
        raise EmptyRegionError(f"No populated hexagons in '{region.name}'. Nothing to draw.")

    name = req.title or (region.name if region.show_default_title else None)
    crs = choose_crs(selection.geometry, req.crs)
    frame = build_frame(
        selection.geometry,
        crs,
        orientation=canvas.orientation,
        size=canvas.size,
        preview=canvas.preview,
        title_band=name is not None,
    )
    outlines = None
    if uses_footprints(frame, selection.cells.mean_cell_area_km2):
        check_memory(len(selection.cells.ids), frame.canvas, footprint=True)
        log.info("Reading hexagon outlines")
        outlines = source.footprints(selection.cells)
    log.info("Building the density grid")
    grid = build_grid(selection, frame, outlines)

    log.info("Rendering")
    credit = credit_text(region.boundary_credit)
    img = compose.render(grid, style, TitleText(name.upper() if name else None, credit), None)

    meta = {
        "popmap_version": __version__,
        "region": {
            "name": region.name,
            "kind": region.kind,
            "identity": region.identity,
            "boundary_source": region.boundary_source,
            "boundary_license": region.boundary_license,
        },
        "population": [
            {
                "name": d.name,
                "iso2": d.iso2,
                "release": d.release,
                "license": d.license,
                "url": d.url,
                "note": KONTUR_NOTE,
            }
            for d in grid.datasets
        ],
        "attribution": _attribution(region, grid.datasets),
        "projection": crs.to_string(),
        "pixel_size_m": grid.pixel_size_m,
        "method": grid.method,
        "canvas": list(grid.canvas),
        "orientation": grid.orientation,
        "total_population": grid.total_population,
        "dropped_parts": [dataclasses.asdict(d) for d in grid.dropped],
        "dropped_population": selection.dropped_population,
        "outside_frame_population": grid.outside_frame_population,
        "style": dataclasses.asdict(style),
    }
    text = json.dumps(meta, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    out = req.out or Path(f"{region.slug}-{style.name}{'-preview' if canvas.preview else ''}.png")
    sidecar = out.with_suffix(".json")
    log.info("Writing %s", out)
    info = PngInfo()
    info.add_itxt("popmap", text)
    _atomic(out, lambda p: img.save(p, format="PNG", pnginfo=info, compress_level=6))
    _atomic(sidecar, lambda p: p.write_text(text, encoding="utf-8"))
    return RenderResult(out, sidecar, grid.total_population)


def _attribution(region: Region, datasets: tuple[DatasetInfo, ...]) -> str:
    data = ", ".join(sorted({f"{d.name} ({d.license})" for d in datasets}))
    return f"Data: {data} · Boundary: {region.boundary_source} ({region.boundary_license})"


def _atomic(path: Path, write: Callable[[Path], object]) -> None:
    """Write through `<path>.part` and rename, so an interrupted run never leaves half a file."""
    tmp = path.with_name(path.name + ".part")
    try:
        write(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

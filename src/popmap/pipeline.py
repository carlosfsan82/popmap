"""Orchestrates region → data → grid → image. The only module that knows the stage order."""

import dataclasses
import hashlib
import json
import logging
import os
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pyproj
from PIL.PngImagePlugin import PngInfo

from popmap import __version__
from popmap.cache import Cache, default_cache
from popmap.errors import EmptyRegionError, RegionOptionError
from popmap.geo import parts
from popmap.geo.parts import DroppedCluster
from popmap.geo.projection import choose_crs
from popmap.geo.rasterize import (
    DensityGrid,
    build_frame,
    build_grid,
    check_memory,
    uses_footprints,
)
from popmap.population import default_source
from popmap.population.base import DatasetInfo, PopulationSource
from popmap.regions.model import Region, RegionRequest, slugify
from popmap.regions.resolver import resolve
from popmap.render import compose
from popmap.render.typography import TitleText, credit_text, load_font
from popmap.settings import GRID_FORMAT_VERSION, PORTRAIT_SIZE, PREVIEW_DIVISOR
from popmap.styles import store
from popmap.styles.model import Style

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
    region: RegionRequest
    canvas: CanvasRequest = CanvasRequest()
    style_ref: str = store.DEFAULT_STYLE  # --style: a style name or a path to a .json file
    # Dotted style fields to replace for this render, e.g. {"glow.strength": 0.3}.
    overrides: dict[str, object] = dataclasses.field(default_factory=dict)
    crs: str | None = None
    title: str | None = None  # --title; default is the region's name
    font: Path | None = None  # --font; default is the bundled Bodoni Moda
    out: Path | None = None
    save_style: str | None = None  # --save-style: save the Effective_Style under this name


@dataclass(frozen=True)
class RenderResult:
    png_path: Path
    sidecar_path: Path
    total_population: float


def render(
    req: RenderRequest, *, source: PopulationSource | None = None, cache: Cache | None = None
) -> RenderResult:
    cache = cache or default_cache()
    style = _effective_style(req)  # before any download, so a bad style or font fails fast
    if req.font is not None:
        load_font(req.font, 12)
    if req.save_style is not None:
        store.check_save_name(req.save_style)
    log.info("Resolving region")
    region = resolve(req.region)
    result = render_region(
        region, req, source=source or default_source(cache), cache=cache, style=style
    )
    if req.save_style is not None:
        log.info("Saved style to %s", store.save(style, req.save_style))
    return result


def render_region(
    region: Region,
    req: RenderRequest,
    *,
    source: PopulationSource,
    cache: Cache,
    style: Style | None = None,
) -> RenderResult:
    """Load → select → grid → render → write, for an already resolved region.

    `style` defaults to the one `req.style_ref` names, with `req.overrides` applied. The
    density grid is cached in `cache`; a hit skips loading, the Part Rule, and gridding.
    """
    style = style or _effective_style(req)
    canvas = req.canvas
    if region.kind == "bbox" and req.title:  # a box has no name of its own; --title names it
        region = dataclasses.replace(region, name=req.title, slug=slugify(req.title) or "bbox")
    name = req.title or (region.name if region.show_default_title else None)
    if not style.title.show:
        name = None  # no title band, so the grid (and its cache key) covers the whole canvas

    key = _grid_key(region, req, source.releases(region.countries), title_band=name is not None)
    cached = _load_grid(cache, key)
    if cached:
        log.info("Using the cached density grid")
        grid, dropped_population = cached
    else:
        grid, dropped_population = _build_grid(region, req, source, title_band=name is not None)
        _save_grid(cache, key, grid, dropped_population)

    log.info("Rendering")
    credit = credit_text(region.boundary_credit)
    img = compose.render(grid, style, TitleText(name.upper() if name else None, credit), req.font)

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
        # From the grid, so a cached grid gives the same text as a fresh one.
        "projection": pyproj.CRS.from_wkt(grid.crs_wkt).to_string(),
        "pixel_size_m": grid.pixel_size_m,
        "method": grid.method,
        "canvas": list(grid.canvas),
        "orientation": grid.orientation,
        "total_population": grid.total_population,
        "dropped_parts": [dataclasses.asdict(d) for d in grid.dropped],
        "dropped_population": dropped_population,
        "outside_frame_population": grid.outside_frame_population,
        "style": style.model_dump(mode="json"),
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


def _effective_style(req: RenderRequest) -> Style:
    return store.apply_overrides(store.resolve(req.style_ref), req.overrides)


def _build_grid(
    region: Region, req: RenderRequest, source: PopulationSource, *, title_band: bool
) -> tuple[DensityGrid, float]:
    """Load cells, run the Part Rule, and grid them. Returns the grid and the dropped population."""
    canvas = req.canvas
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

    frame = build_frame(
        selection.geometry,
        choose_crs(selection.geometry, req.crs),
        orientation=canvas.orientation,
        size=canvas.size,
        preview=canvas.preview,
        title_band=title_band,
    )
    outlines = None
    if uses_footprints(frame, selection.cells.mean_cell_area_km2):
        check_memory(len(selection.cells.ids), frame.canvas, footprint=True)
        log.info("Reading hexagon outlines")
        outlines = source.footprints(selection.cells)
    log.info("Building the density grid")
    return build_grid(selection, frame, outlines), selection.dropped_population


def _grid_key(
    region: Region, req: RenderRequest, datasets: tuple[DatasetInfo, ...], *, title_band: bool
) -> str:
    """Every input that changes the grid. Canvas and CRS are as requested, not as resolved."""
    c = req.canvas
    spec = {
        "v": GRID_FORMAT_VERSION,
        "region": region.identity,
        "all_parts": req.region.all_parts,
        "datasets": [[d.iso2, d.release] for d in datasets],
        "crs": req.crs or "auto",
        "canvas": f"{c.width}x{c.height}" if c.size else c.orientation,
        "preview": c.preview,
        "title_band": title_band,
    }
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:32]


def _save_grid(cache: Cache, key: str, grid: DensityGrid, dropped_population: float) -> None:
    header = {f.name: getattr(grid, f.name) for f in dataclasses.fields(grid)}
    del header["density"]
    header["dropped"] = [dataclasses.asdict(d) for d in grid.dropped]
    header["datasets"] = [dataclasses.asdict(d) for d in grid.datasets]
    header["dropped_population"] = dropped_population
    with cache.put_stream("grids", f"{key}.npz") as f:
        np.savez_compressed(f, density=grid.density, header=np.array(json.dumps(header)))


def _load_grid(cache: Cache, key: str) -> tuple[DensityGrid, float] | None:
    """The cached grid and dropped population, or None. A corrupt file is deleted."""
    path = cache.get("grids", f"{key}.npz")
    if path is None:
        return None
    try:
        with np.load(path) as z:
            density, h = z["density"], json.loads(str(z["header"]))
        dropped_population = float(h.pop("dropped_population"))
        h["transform"], h["canvas"] = tuple(h["transform"]), tuple(h["canvas"])
        h["dropped"] = tuple(
            DroppedCluster(**{**d, "centroid_lonlat": tuple(d["centroid_lonlat"])})
            for d in h["dropped"]
        )
        h["datasets"] = tuple(DatasetInfo(**d) for d in h["datasets"])
        return DensityGrid(density=density, **h), dropped_population
    except (OSError, EOFError, ValueError, KeyError, TypeError, zipfile.BadZipFile, zlib.error):
        log.warning("The cached density grid %s is unreadable; rebuilding it", path.name)
        path.unlink(missing_ok=True)
        return None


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

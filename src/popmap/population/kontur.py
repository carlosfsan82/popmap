"""Kontur Population (H3 resolution 8) from the per-country files on HDX."""

import logging
import re
from collections.abc import Iterator, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import h3
import numpy as np
import numpy.typing as npt
import pyogrio
import pyogrio.raw
import pyproj
import shapely

from popmap import net
from popmap.cache import Cache
from popmap.errors import PopulationDataMissingError
from popmap.population.base import DatasetInfo, PopulationCells
from popmap.regions.countries import kontur_country
from popmap.regions.model import Region

log = logging.getLogger(__name__)

HDX_SEARCH = "https://data.humdata.org/api/3/action/package_search"
DATASET_NAME = "Kontur Population"
CRS = "EPSG:3857"
# Pad of the bbox prefilter for non-country regions, whose cells are then tested against
# the region polygon. A country reads its whole files, with no filter.
BBOX_PAD_DEG = 0.05
MAX_MERCATOR_LAT = 85.05
WORLD_HALF_WIDTH_M = 20037508.342789244  # EPSG:3857 x at ±180
CHUNK_ROWS = 500_000  # rows read at a time, so only one chunk of outlines is ever in memory


class KonturSource:
    def __init__(self, cache: Cache | None = None) -> None:
        self.cache = cache

    def releases(self, countries: Sequence[str]) -> tuple[DatasetInfo, ...]:
        return tuple(self._release(iso2) for iso2 in countries)

    def estimate_rows(self, region: Region) -> int:
        return sum(
            pyogrio.read_info(self._file(d))["features"] for d in self.releases(region.countries)
        )

    def load(self, region: Region) -> PopulationCells:
        datasets = self.releases(region.countries)
        # A country keeps every cell of its files, even outside a coarse outline's box.
        country = region.kind == "country"
        bounds = None if country else shapely.bounds(shapely.get_parts(region.geometry))
        per_file = []
        for d in datasets:
            # Keep only plain arrays per chunk; the outlines are dropped once the centers exist.
            chunks = [(i, p, *_centers_4326(g)) for i, p, g in self._chunks(d, bounds)]
            arrays = [np.concatenate([c[k] for c in chunks]) for k in range(4)]
            # A cell crossing ±180 lies in both bboxes of a split shape; keep it once per file.
            _, once = np.unique(arrays[0], return_index=True)
            per_file.append([a[once] for a in arrays])
        ids, pop, lon, lat = (np.concatenate([f[k] for f in per_file]) for k in range(4))

        # One row per H3 cell. A border cell appears in each neighbor's file with that
        # country's share of its people, so the rows add up: the sums match Kontur's global
        # file exactly (checked around Basel, Strasbourg, and Konstanz).
        order = np.argsort(ids, kind="stable")
        ids, pop, lon, lat = ids[order], pop[order], lon[order], lat[order]
        first = np.ones(len(ids), dtype=bool)
        first[1:] = ids[1:] != ids[:-1]
        if len(ids):
            pop = np.add.reduceat(pop, first.nonzero()[0])
        ids, lon, lat = ids[first], lon[first], lat[first]
        if not country:
            keep = shapely.contains_xy(region.geometry, lon, lat)
            ids, pop, lon, lat = ids[keep], pop[keep], lon[keep], lat[keep]

        log.info("Kept %d populated hexagons", len(ids))
        return PopulationCells(
            ids=ids,
            lon=lon,
            lat=lat,
            population=pop,
            mean_cell_area_km2=_mean_cell_area(ids),
            datasets=datasets,
        )

    def footprints(self, cells: PopulationCells) -> tuple[npt.NDArray[np.object_], str]:
        """Read the files again and keep the outlines of `cells`, in cells.ids order."""
        out = np.full(len(cells.ids), None, dtype=object)
        bounds = np.column_stack([cells.lon, cells.lat, cells.lon, cells.lat])
        for d in cells.datasets:
            for ids, _, geoms in self._chunks(d, bounds):
                i = np.minimum(np.searchsorted(cells.ids, ids), len(cells.ids) - 1)
                hit = cells.ids[i] == ids
                out[i[hit]] = geoms[hit]
        if missing := int(np.count_nonzero(shapely.is_missing(out))):
            raise ValueError(f"{missing} cells have no outline in the Kontur files")
        return out, CRS

    def _release(self, iso2: str) -> DatasetInfo:
        country = kontur_country(iso2)
        result = net.get_json(
            HDX_SEARCH,
            {"fq": f"organization:kontur AND groups:{country.iso3.lower()}", "rows": 50},
            cache=self.cache,
        )["result"]
        pattern = re.compile(rf"^kontur_population_{iso2}_(\d{{8}})\.gpkg(\.gz)?$")
        found: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
            (m.group(1), pkg, res)
            for pkg in result["results"]
            for res in pkg["resources"]
            if (m := pattern.match(res["name"]))
        ]
        if not found:
            raise PopulationDataMissingError(
                f"No Kontur Population file for {country.name} ({iso2}).",
                "Change the shape so it does not cover that country.",
            )
        day, pkg, res = max(found, key=lambda f: f[0])
        return DatasetInfo(
            name=DATASET_NAME,
            iso2=iso2,
            release=date(int(day[:4]), int(day[4:6]), int(day[6:])).isoformat(),
            license=pkg["license_title"],
            url=res["url"],
        )

    def _file(self, d: DatasetInfo) -> Path:
        key = f"{d.iso2}_{d.release.replace('-', '')}.gpkg"
        return net.download(
            d.url, kind="kontur", key=key, gunzip=d.url.endswith(".gz"), cache=self.cache
        )

    def _chunks(self, d: DatasetInfo, bounds: Any) -> Iterator[tuple[Any, Any, Any]]:
        """(S15 h3 ids, populations, EPSG:3857 outlines) per chunk of at most CHUNK_ROWS rows,
        for the cells in the padded bboxes around `bounds` (lon/lat rows of w, s, e, n),
        or the whole file when `bounds` is None."""
        path = self._file(d)
        if (file_crs := pyogrio.read_info(path)["crs"]) != CRS:
            raise ValueError(f"{path} is in {file_crs}, expected {CRS}")
        to_file = pyproj.Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
        boxes: list[Any] = [None]
        if bounds is not None:
            boxes = [to_file.transform_bounds(*b) for b in _bboxes(bounds)]
        for bbox in boxes:
            log.info("Reading %s", path.name)
            skip = 0
            while True:
                meta, _, wkb, data = pyogrio.raw.read(
                    path,
                    columns=["h3", "population"],
                    bbox=bbox,
                    skip_features=skip,
                    max_features=CHUNK_ROWS,
                )
                f = dict(zip(meta["fields"], data, strict=True))
                ids, pop = f["h3"].astype("S15"), f["population"].astype(np.float64)
                yield ids, pop, shapely.from_wkb(wkb)
                if len(wkb) < CHUNK_ROWS:
                    break
                skip += CHUNK_ROWS


def _bboxes(b: Any) -> list[tuple[float, float, float, float]]:
    """Padded lon/lat bboxes to read around bounds rows (w, s, e, n).

    A shape that wraps ±180 (the box is narrower with negative longitudes shifted by +360)
    gets one bbox per side, with each row on the side of its center."""
    xs = b[:, [0, 2]]
    # Both signs are needed: with all-negative longitudes the two spreads are equal and
    # float rounding after +360 could make the shifted one look smaller, leaving one side empty.
    if (xs < 0).any() and (xs >= 0).any() and np.ptp(np.where(xs < 0, xs + 360, xs)) < np.ptp(xs):
        east = (b[:, 0] + b[:, 2]) >= 0
        groups = [b[east], b[~east]]
    else:
        groups = [b]
    return [
        (
            max(g[:, 0].min() - BBOX_PAD_DEG, -180.0),
            max(g[:, 1].min() - BBOX_PAD_DEG, -MAX_MERCATOR_LAT),
            min(g[:, 2].max() + BBOX_PAD_DEG, 180.0),
            min(g[:, 3].max() + BBOX_PAD_DEG, MAX_MERCATOR_LAT),
        )
        for g in groups
    ]


def _centers_4326(footprints: Any) -> tuple[Any, Any]:
    # A cell crossing ±180 is stored as two pieces at opposite edges of the map. Move the
    # western piece one world width east so the centroid lands on the cell, then wrap.
    b = shapely.bounds(footprints)
    wide = b[:, 2] - b[:, 0] > WORLD_HALF_WIDTH_M
    if wide.any():
        footprints = footprints.copy()
        footprints[wide] = shapely.transform(
            footprints[wide],
            lambda xy: xy + np.where(xy[:, :1] < 0, [2 * WORLD_HALF_WIDTH_M, 0.0], 0.0),
        )
    c = shapely.centroid(footprints)
    to_lonlat = pyproj.Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    lon, lat = to_lonlat.transform(shapely.get_x(c), shapely.get_y(c))
    return (np.asarray(lon) + 180) % 360 - 180, lat


def _mean_cell_area(ids: Any) -> float:
    # ponytail: sampled mean of ≤10k cells; enough for the case threshold, swap for a full pass
    # if the threshold ever needs to be exact.
    sample = ids[:: max(1, len(ids) // 10_000)]
    areas = [h3.cell_area(c.decode(), unit="km^2") for c in sample]
    return float(np.mean(areas)) if areas else 0.0

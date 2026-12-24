"""The Part Rule: drop far-flung Clusters of a region's Parts and the cells that belong to them."""

import logging
from dataclasses import dataclass, replace

import numpy as np
import pyproj
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from shapely.geometry import MultiPolygon

from popmap.population.base import PopulationCells
from popmap.regions.model import Region
from popmap.settings import PART_GAP_M, PART_MIN_SHARE

log = logging.getLogger(__name__)

RULE_KINDS = {"country", "admin1", "admin2", "place"}


@dataclass(frozen=True)
class DroppedCluster:
    centroid_lonlat: tuple[float, float]
    population: float
    part_count: int


@dataclass(frozen=True)
class Selection:
    geometry: MultiPolygon  # kept Parts, EPSG:4326
    cells: PopulationCells  # kept cells
    dropped: tuple[DroppedCluster, ...]
    dropped_population: float


def select(region: Region, cells: PopulationCells, *, all_parts: bool) -> Selection:
    """Apply the Part Rule. geojson and bbox regions, and all_parts, keep everything."""
    if all_parts or region.kind not in RULE_KINDS:
        return Selection(region.geometry, cells, (), 0.0)

    parts = shapely.get_parts(region.geometry)
    # Equal-area metres centered on the largest Part: continuous across ±180.
    lon, lat = shapely.centroid(parts[np.argmax(shapely.area(parts))]).coords[0]
    laea = f"+proj=laea +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m"
    fwd = pyproj.Transformer.from_crs("EPSG:4326", laea, always_xy=True)
    back = pyproj.Transformer.from_crs(laea, "EPSG:4326", always_xy=True)
    proj_parts = shapely.transform(parts, lambda xy: np.column_stack(fwd.transform(*xy.T)))

    tree = shapely.STRtree(proj_parts)
    pairs = tree.query(proj_parts, predicate="dwithin", distance=PART_GAP_M)
    n = len(parts)
    adjacency = coo_matrix((np.ones(pairs.shape[1]), (pairs[0], pairs[1])), shape=(n, n))
    n_clusters, cluster_of_part = connected_components(adjacency, directed=False)

    x, y = fwd.transform(cells.lon, cells.lat)
    # Most cells lie inside a Part. Finding those per Part with a bounding-box filter and
    # contains_xy is fast; query_nearest on millions of points against detailed outlines is not.
    nearest = np.full(len(x), -1)
    dist = np.zeros(len(x))
    by_x = np.argsort(x)
    sorted_x = x[by_x]
    shapely.prepare(proj_parts)
    for i, (minx, miny, maxx, maxy) in enumerate(shapely.bounds(proj_parts)):
        box = by_x[np.searchsorted(sorted_x, minx) : np.searchsorted(sorted_x, maxx, side="right")]
        box = box[(y[box] >= miny) & (y[box] <= maxy)]
        nearest[box[shapely.contains_xy(proj_parts[i], x[box], y[box])]] = i
    if len(outside := np.flatnonzero(nearest < 0)):
        (_, nearest[outside]), dist[outside] = tree.query_nearest(
            shapely.points(x[outside], y[outside]), return_distance=True, all_matches=False
        )
    cluster_of_cell = cluster_of_part[nearest]
    cluster_pop = np.bincount(cluster_of_cell, weights=cells.population, minlength=n_clusters)
    kept_cluster = cluster_pop >= PART_MIN_SHARE * cells.population.sum()
    keep = kept_cluster[cluster_of_cell] & (dist < PART_GAP_M)

    dropped = []
    for c in np.flatnonzero(~kept_cluster):
        members = cluster_of_part == c
        cx, cy = shapely.centroid(shapely.union_all(proj_parts[members])).coords[0]
        clon, clat = back.transform(cx, cy)
        dropped.append(DroppedCluster((clon, clat), float(cluster_pop[c]), int(members.sum())))
        log.warning(
            "Dropped %d part(s) near lat %.2f, lon %.2f with %s people (--all-parts keeps them)",
            members.sum(),
            clat,
            clon,
            f"{cluster_pop[c]:,.0f}",
        )
    dropped_population = float(cells.population[~keep].sum())
    if far := float(cells.population[~keep & kept_cluster[cluster_of_cell]].sum()):
        log.warning(
            "Dropped %s people %.0f km or more from the region outline",
            f"{far:,.0f}",
            PART_GAP_M / 1000,
        )

    kept_cells = replace(
        cells,
        ids=cells.ids[keep],
        lon=cells.lon[keep],
        lat=cells.lat[keep],
        population=cells.population[keep],
    )
    kept_geometry = MultiPolygon(list(parts[kept_cluster[cluster_of_part]]))
    return Selection(kept_geometry, kept_cells, tuple(dropped), dropped_population)

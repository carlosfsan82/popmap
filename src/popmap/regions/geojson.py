"""A user-supplied GeoJSON file (EPSG:4326) → Region."""

import hashlib
import json
from pathlib import Path
from typing import Any

import shapely
from shapely.errors import GEOSException
from shapely.geometry import shape

from popmap.errors import InvalidGeoJSONError
from popmap.regions.countries import kontur_codes
from popmap.regions.model import Region, slugify, to_multipolygon

_POLYGONS = {"Polygon", "MultiPolygon"}
_ONLY_POLYGONS = "Only Polygon or MultiPolygon can define a region."


def read(path: Path) -> Region:
    """Read, check, and dissolve the file's polygons. Raises InvalidGeoJSONError."""
    try:
        raw = path.read_bytes()
    except OSError as err:
        raise InvalidGeoJSONError(
            f"Cannot read {path}: {err.strerror}.", "Check the path to --geojson."
        ) from err
    try:
        geoms = [shape(g) for g in _geometries(json.loads(raw))]
    except (ValueError, TypeError, KeyError, AttributeError, GEOSException) as err:
        raise InvalidGeoJSONError(
            f"{path.name} is not valid GeoJSON.",
            "Give a Polygon, MultiPolygon, Feature or FeatureCollection.",
        ) from err

    other = sorted({g.geom_type for g in geoms} - _POLYGONS)
    if other:
        raise InvalidGeoJSONError(
            f"{path.name} contains {', '.join(other)} geometry.", _ONLY_POLYGONS
        )
    geoms = [g for g in geoms if not g.is_empty]
    if not geoms:
        raise InvalidGeoJSONError(f"{path.name} contains no polygons.", _ONLY_POLYGONS)
    w, s, e, n = shapely.total_bounds(geoms)
    if not (-180 <= w <= e <= 180 and -90 <= s <= n <= 90):
        raise InvalidGeoJSONError(
            f"{path.name} has coordinates outside longitude -180..180 or latitude -90..90.",
            "GeoJSON must be in EPSG:4326, longitude and latitude in degrees.",
        )
    geometry = to_multipolygon(geoms)
    if geometry.is_empty:
        raise InvalidGeoJSONError(f"{path.name} contains no polygon with an area.", _ONLY_POLYGONS)

    name = path.stem.replace("-", " ").replace("_", " ").strip() or path.stem
    return Region(
        name=name,
        kind="geojson",
        geometry=geometry,
        identity=f"geojson:{hashlib.sha256(raw).hexdigest()[:16]}",
        countries=kontur_codes(geometry, name),
        boundary_source=f"User file {path.name}",
        boundary_license="Supplied by the user",
        boundary_credit=None,  # no boundary credit for user shapes (Req 13.4)
        show_default_title=True,
        slug=slugify(name) or "region",
    )


def _geometries(obj: Any) -> list[dict[str, Any]]:
    """The geometry objects in a GeoJSON object. Features with a null geometry are skipped."""
    kind = obj["type"]
    if kind == "FeatureCollection":
        return [g for f in obj["features"] for g in _geometries(f)]
    if kind == "Feature":
        return [] if obj["geometry"] is None else [obj["geometry"]]
    return [obj]

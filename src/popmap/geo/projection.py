"""Choose a projection for a region: UTM when narrow, Lambert azimuthal equal-area otherwise."""

import math

import numpy as np
import pyproj
import shapely
from shapely.geometry import MultiPolygon

from popmap.errors import InvalidCRSError
from popmap.settings import UTM_MAX_SPAN_DEG


def lon_span_and_center(geom: MultiPolygon) -> tuple[float, float, float]:
    """(span_deg, center_lon, center_lat) of the bounding box, antimeridian-aware.

    The box is measured twice: as is, and with negative longitudes shifted by +360.
    The narrower one wins, so Fiji or the Aleutians (Parts on both sides of ±180)
    get one compact box instead of one that wraps the globe.
    """
    b = shapely.bounds(shapely.get_parts(geom))  # (n, 4): minx, miny, maxx, maxy
    xs = b[:, [0, 2]]
    lo, hi = xs.min(), xs.max()
    shifted = np.where(xs < 0, xs + 360, xs)
    if shifted.max() - shifted.min() < hi - lo:
        lo, hi = shifted.min(), shifted.max()
    center_lon = (lo + hi) / 2
    center_lon = (center_lon + 180) % 360 - 180  # back to [-180, 180)
    return float(hi - lo), float(center_lon), float((b[:, 1].min() + b[:, 3].max()) / 2)


def choose_crs(geom: MultiPolygon, override: str | None) -> pyproj.CRS:
    """The --crs value if given, else UTM for spans under 6°, else LAEA on the box center."""
    if override is not None:
        try:
            return pyproj.CRS.from_user_input(override)
        except pyproj.exceptions.CRSError:
            raise InvalidCRSError(
                f"Unknown CRS '{override}'.", "Use any CRS pyproj accepts, e.g. EPSG:3035."
            ) from None
    span, lon, lat = lon_span_and_center(geom)
    if span < UTM_MAX_SPAN_DEG:
        zone = min(math.floor((lon + 180) / 6) + 1, 60)
        return pyproj.CRS.from_epsg((32600 if lat >= 0 else 32700) + zone)
    return pyproj.CRS.from_proj4(
        f"+proj=laea +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs"
    )

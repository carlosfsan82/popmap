"""RegionRequest (what the user asked for) and Region (what it resolved to)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from popmap.regions.countries import normalize


@dataclass(frozen=True)
class RegionRequest:
    country: str | None = None
    admin1: str | None = None
    admin2: str | None = None
    place: str | None = None
    place_result: int = 1
    geojson: Path | None = None
    bbox: tuple[float, float, float, float] | None = None
    all_parts: bool = False


@dataclass(frozen=True)
class Region:
    name: str  # display name; default title text
    kind: Literal["country", "admin1", "admin2", "place", "geojson", "bbox"]
    geometry: MultiPolygon  # EPSG:4326
    identity: str  # stable cache key, never the display name alone
    countries: tuple[str, ...]  # ISO2 codes of Kontur files to load, sorted
    boundary_source: str
    boundary_license: str
    boundary_credit: str | None  # text for the image credit; None if not required
    show_default_title: bool
    slug: str  # for the default output name


def to_multipolygon(geoms: BaseGeometry | Sequence[BaseGeometry]) -> MultiPolygon:
    """Make valid, dissolve, and keep only the polygon parts, as one MultiPolygon."""
    merged = shapely.union_all(shapely.make_valid(geoms))
    parts = shapely.get_parts(merged)  # one level: Multi* or collection
    return MultiPolygon([p for g in parts for p in shapely.get_parts(g) if isinstance(p, Polygon)])


def slugify(text: str) -> str:
    """Accents removed, lowercase, each run of non-alphanumerics replaced by '-'."""
    return re.sub(r"[^a-z0-9]+", "-", normalize(text)).strip("-")

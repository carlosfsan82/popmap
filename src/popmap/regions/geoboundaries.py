"""geoBoundaries gbOpen: country, state, and county outlines with their source and license."""

import difflib
import logging
from dataclasses import dataclass
from typing import Any

import geopandas as gpd
import pyogrio
import shapely
from shapely.geometry.base import BaseGeometry

from popmap import net
from popmap.errors import AdminLevelMissingError, DownloadError
from popmap.regions.countries import normalize

log = logging.getLogger(__name__)

API = "https://www.geoboundaries.org/api/current/gbOpen/{iso3}/{level}/"
CREDIT = "geoBoundaries"
_NO_ATTRIBUTION = ("public domain", "cc0")


@dataclass(frozen=True)
class Boundary:
    meta: dict[str, Any]  # API metadata: boundaryID, boundaryName, boundaryLicense, ...
    features: gpd.GeoDataFrame  # shapeName, shapeISO, shapeID, shapeGroup, shapeType; EPSG:4326

    @property
    def source(self) -> str:
        m = self.meta
        level = f"{m['boundaryISO']} {m['boundaryType']}"
        return f"geoBoundaries gbOpen {level} ({m['boundarySource']})"

    @property
    def credit(self) -> str | None:
        """'geoBoundaries' unless the license is public domain or CC0."""
        lic = self.meta["boundaryLicense"].casefold()
        return None if any(s in lic for s in _NO_ATTRIBUTION) else CREDIT


def fetch(iso3: str, level: str, country_name: str) -> Boundary:
    """Metadata and features for one country and level, e.g. ("BRA", "ADM0").

    Raises AdminLevelMissingError when geoBoundaries has no file at that level.
    """
    try:
        meta = net.get_json(API.format(iso3=iso3, level=level))
    except DownloadError as e:
        if e.status == 404:
            raise AdminLevelMissingError(
                f"geoBoundaries has no {level} boundaries for {country_name}."
            ) from None
        raise
    key = f"{meta['boundaryID']}.geojson"
    path = net.download(meta["gjDownloadURL"], kind="boundaries", key=key)
    log.info("Reading %s %s boundaries", iso3, level)
    gdf = pyogrio.read_dataframe(path)
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)
    return Boundary(meta, gdf)


def inside(features: gpd.GeoDataFrame, area: BaseGeometry) -> gpd.GeoDataFrame:
    """The features whose point_on_surface lies inside area."""
    return features[shapely.contains(area, shapely.point_on_surface(features.geometry.values))]


def match(features: gpd.GeoDataFrame, text: str) -> gpd.GeoDataFrame:
    """Features whose shapeID is text, else whose shapeName matches ignoring case and accents."""
    by_id = features[features["shapeID"] == text]
    if len(by_id):
        return by_id
    return features[features["shapeName"].fillna("").map(normalize) == normalize(text)]


def closest_names(features: gpd.GeoDataFrame, text: str) -> list[str]:
    """Up to 5 shapeNames closest to text, ignoring case and accents."""
    by_key = {normalize(n): n for n in features["shapeName"].dropna()}
    return [by_key[k] for k in difflib.get_close_matches(normalize(text), by_key, n=5, cutoff=0.6)]


def containing_names(features: gpd.GeoDataFrame, geoms: Any) -> list[str]:
    """For each geometry, the shapeName of the feature containing its point_on_surface, or ''."""
    tree = shapely.STRtree(features.geometry.values)
    hit_geom, hit_feature = tree.query(shapely.point_on_surface(geoms), predicate="within")
    names = dict(zip(hit_geom.tolist(), features["shapeName"].iloc[hit_feature], strict=True))
    return [names.get(i, "") for i in range(len(geoms))]

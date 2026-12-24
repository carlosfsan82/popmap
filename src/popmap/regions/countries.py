"""Bundled Natural Earth 1:50m country lookup: codes and names, and which countries a shape touches.

Too coarse to clip or frame a map; used only to find countries.
"""

import difflib
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import pyogrio
import shapely
from shapely.geometry.base import BaseGeometry

from popmap.errors import EmptyRegionError, PopulationDataMissingError, UnknownCountryError

ASSET = Path(__file__).parent.parent / "assets" / "countries" / "ne_50m_admin_0_countries.gpkg"
_NAME_FIELDS = ("ADMIN", "NAME", "NAME_LONG", "FORMAL_EN", "NAME_EN")
# Natural Earth ADM0_A3 -> the code geoBoundaries and HDX use, where they differ.
_ISO3 = {"KOS": "XKX"}

BBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class Country:
    name: str  # Natural Earth ADMIN
    iso2: str | None  # None for the few entries with no ISO2 at all (e.g. Somaliland)
    iso3: str


# Parent ISO2 -> territories with their own Kontur file, with a (west, south, east, north) box
# around each. geoBoundaries ADM0 and Natural Earth fold some of them into the parent.
# Checked against HDX (groups:{iso3}) in December 2026: each has kontur_population_{ISO2}_20261201.
OVERSEAS: dict[str, tuple[tuple[Country, BBox], ...]] = {
    "FR": (
        (Country("French Guiana", "GF", "GUF"), (-54.7, 2.0, -51.5, 6.0)),
        (Country("Guadeloupe", "GP", "GLP"), (-61.9, 15.8, -60.9, 16.6)),
        (Country("Martinique", "MQ", "MTQ"), (-61.3, 14.35, -60.75, 14.95)),
        (Country("Réunion", "RE", "REU"), (55.15, -21.45, 55.9, -20.8)),
        (Country("Mayotte", "YT", "MYT"), (44.9, -13.1, 45.35, -12.55)),
    ),
    "US": (
        (Country("Puerto Rico", "PR", "PRI"), (-68.0, 17.8, -65.2, 18.6)),
        (Country("Guam", "GU", "GUM"), (144.55, 13.15, 145.05, 13.75)),
        (Country("United States Virgin Islands", "VI", "VIR"), (-65.15, 17.6, -64.5, 18.45)),
        (Country("American Samoa", "AS", "ASM"), (-171.15, -14.6, -168.1, -11.0)),
        (Country("Northern Mariana Islands", "MP", "MNP"), (144.85, 14.05, 146.1, 20.6)),
    ),
}
_TERRITORIES = {t.iso2: t for ts in OVERSEAS.values() for t, _ in ts}


def normalize(text: str) -> str:
    """NFKD, drop accents, casefold, collapse whitespace."""
    s = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.casefold()).strip()


def _code(value: Any) -> str | None:
    return value if isinstance(value, str) and value and value != "-99" else None


@cache
def _table() -> tuple[Any, list[Country], dict[str, int], dict[str, int]]:
    """(GeoDataFrame, countries by row, code -> row, normalized name -> row)."""
    gdf = pyogrio.read_dataframe(ASSET)
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)
    countries = []
    for r in gdf.itertuples():  # ~240 rows
        iso3 = _code(r.ISO_A3_EH) or _ISO3.get(r.ADM0_A3, r.ADM0_A3)
        countries.append(Country(r.ADMIN, _code(r.ISO_A2_EH), iso3))
    codes: dict[str, int] = {}
    for i, c in enumerate(countries):  # official codes win over ADM0_A3
        for code in (c.iso2, c.iso3):
            if code:
                codes.setdefault(code.casefold(), i)
    for i, a3 in enumerate(gdf["ADM0_A3"]):
        codes.setdefault(a3.casefold(), i)
    names: dict[str, int] = {}
    for field in _NAME_FIELDS:
        for i, n in enumerate(gdf[field]):
            if isinstance(n, str) and n:
                names.setdefault(normalize(n), i)
    return gdf, countries, codes, names


def lookup_country(text: str) -> Country:
    """Resolve an ISO2 code, ISO3 code, or English name. Raises UnknownCountryError."""
    _, countries, codes, names = _table()
    key = normalize(text)
    i = codes.get(key) if len(key) in (2, 3) else None
    if i is None:
        i = names.get(key)
    if i is not None:
        return countries[i]
    close = difflib.get_close_matches(key, names, n=20, cutoff=0.6)
    suggestions = list(dict.fromkeys(countries[names[k]].name for k in close))[:5]
    hint = (
        f"Did you mean: {', '.join(suggestions)}?"
        if suggestions
        else "Use an ISO2 or ISO3 code or an English country name."
    )
    raise UnknownCountryError(f"Unknown country {text!r}.", hint)


def countries_touching(geom: BaseGeometry) -> list[Country]:
    """Countries whose Natural Earth polygon intersects geom (EPSG:4326), sorted by ISO3."""
    gdf, countries, _, _ = _table()
    hits = gdf.geometry.intersects(geom).to_numpy().nonzero()[0]
    return sorted((countries[i] for i in hits), key=lambda c: c.iso3)


def kontur_country(iso2: str) -> Country:
    """The country or OVERSEAS territory whose Kontur file carries this ISO2 code."""
    return _TERRITORIES.get(iso2) or lookup_country(iso2)


def kontur_codes(geom: BaseGeometry, name: str, country: Country | None = None) -> tuple[str, ...]:
    """Sorted ISO2 codes of the Kontur files a region needs.

    With `country` (country, admin1, admin2 regions) that country, otherwise every Natural
    Earth country `geom` touches; plus each one's OVERSEAS territories whose box `geom` meets.
    Raises EmptyRegionError when `geom` touches no country, and PopulationDataMissingError for
    a touched country with no ISO2 code, since Kontur names its files by ISO2.
    """
    parents = [country] if country else countries_touching(geom)
    if not parents:
        raise EmptyRegionError(
            f"'{name}' touches no country. Nothing to draw.",
            "Check that the shape covers land, in longitude/latitude order.",
        )
    parents += [
        t
        for c in parents
        for t, box in OVERSEAS.get(c.iso2 or "", ())
        if geom.intersects(shapely.box(*box))
    ]
    codes = set()
    for c in parents:
        if c.iso2 is None:
            raise PopulationDataMissingError(
                f"No Kontur Population file for {c.name}: it has no ISO 3166 alpha-2 code.",
                f"Choose a region that does not cover {c.name}.",
            )
        codes.add(c.iso2)
    return tuple(sorted(codes))

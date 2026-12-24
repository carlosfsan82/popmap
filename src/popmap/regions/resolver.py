"""RegionRequest -> Region."""

from typing import Any

import geopandas as gpd

from popmap.errors import (
    AdminLevelMissingError,
    AmbiguousAdminAreaError,
    RegionOptionError,
    UnknownAdminAreaError,
)
from popmap.regions import bbox, geoboundaries, geojson, nominatim
from popmap.regions.countries import Country, kontur_codes, lookup_country
from popmap.regions.model import Region, RegionRequest, slugify, to_multipolygon

_CHOOSE_ONE = "Choose exactly one region: --country, --place, --geojson or --bbox."


def resolve(req: RegionRequest) -> Region:
    _check_options(req)
    if req.country and not (req.admin1 or req.admin2):
        return _country(req.country)
    if req.country:
        return _admin(req.country, req.admin1, req.admin2)
    if req.geojson is not None:
        return geojson.read(req.geojson)
    if req.place is not None:
        return nominatim.resolve_place(req.place, req.place_result)
    if req.bbox is not None:
        return bbox.region(req.bbox)
    raise NotImplementedError("Only --country is supported so far.")  # Phase 2


def _check_options(req: RegionRequest) -> None:
    """Exactly one region option; --admin1/--admin2 only with --country."""
    if req.country is None:
        for opt, value in (("--admin1", req.admin1), ("--admin2", req.admin2)):
            if value is not None:
                raise RegionOptionError(
                    f"{opt} needs --country.", f"For example: --country USA {opt} {value!r}"
                )
    options = {
        "--country": req.country,
        "--place": req.place,
        "--geojson": req.geojson,
        "--bbox": req.bbox,
    }
    given = [opt for opt, value in options.items() if value is not None]
    if not given:
        raise RegionOptionError("No region given.", _CHOOSE_ONE)
    if len(given) > 1:
        raise RegionOptionError(f"Several regions given: {', '.join(given)}.", _CHOOSE_ONE)


def _country(text: str) -> Region:
    c = lookup_country(text)
    b = geoboundaries.fetch(c.iso3, "ADM0", c.name)
    name = b.meta["boundaryName"]
    geometry = to_multipolygon(list(b.features.geometry))
    return Region(
        name=name,
        kind="country",
        geometry=geometry,
        identity=f"gb:{b.meta['boundaryID']}",
        countries=kontur_codes(geometry, name, c),
        boundary_source=b.source,
        boundary_license=b.meta["boundaryLicense"],
        boundary_credit=b.credit,
        show_default_title=True,
        slug=slugify(name),
    )


def _admin(country: str, admin1: str | None, admin2: str | None) -> Region:
    """A state (ADM1) or county (ADM2), optionally restricted to a state."""
    c = lookup_country(country)
    state: Any = None
    if admin1:
        b = geoboundaries.fetch(c.iso3, "ADM1", c.name)
        state = area = _pick(b.features, admin1, "ADM1", c)
    if admin2:
        b = geoboundaries.fetch(c.iso3, "ADM2", c.name)
        pool = b.features if state is None else geoboundaries.inside(b.features, state.geometry)
        area = _pick(pool, admin2, "ADM2", c, state)
    slug = slugify(area.shapeName)
    if admin1 and admin2:
        slug = f"{slugify(state.shapeName)}-{slug}"
    geometry = to_multipolygon(area.geometry)
    return Region(
        name=area.shapeName,
        kind="admin2" if admin2 else "admin1",
        geometry=geometry,
        identity=f"gb:{b.meta['boundaryID']}:{area.shapeID}",
        countries=kontur_codes(geometry, area.shapeName, c),
        boundary_source=b.source,
        boundary_license=b.meta["boundaryLicense"],
        boundary_credit=b.credit,
        show_default_title=True,
        slug=slug,
    )


def _pick(features: gpd.GeoDataFrame, text: str, level: str, c: Country, state: Any = None) -> Any:
    """The one feature matching text by shapeID or shapeName. `state` is the given ADM1 row."""
    found = geoboundaries.match(features, text)
    where = f"{state.shapeName}, {c.name}" if state is not None else c.name
    if len(found) == 0:
        close = geoboundaries.closest_names(features, text)
        hint = f"Closest: {', '.join(close)}" if close else f"Check the {level} names for {where}."
        raise UnknownAdminAreaError(f"No {level} area named {text!r} in {where}.", hint)
    if len(found) > 1:
        total = len(found)
        more = f" and {total - 10} more" if total > 10 else ""
        found = found.iloc[:10]  # file order, which is stable for a cached file
        ids = found["shapeID"].tolist()
        if level == "ADM1":
            listed = [f"{n} (shapeID {i})" for n, i in zip(found["shapeName"], ids, strict=True)]
            raise AmbiguousAdminAreaError(
                f"{text!r} matches {total} ADM1 areas: {', '.join(listed)}{more}.",
                "Pass a shapeID.",
            )
        if state is not None:
            parents = [state.shapeName] * len(found)
        else:
            try:
                adm1 = geoboundaries.fetch(c.iso3, "ADM1", c.name).features
                parents = geoboundaries.containing_names(adm1, found.geometry.values)
            except AdminLevelMissingError:
                parents = [""] * len(found)
        listed = [
            f"{n} (shapeID {i}, in {p})" if p else f"{n} (shapeID {i})"
            for n, i, p in zip(found["shapeName"], ids, parents, strict=True)
        ]
        raise AmbiguousAdminAreaError(
            f"{text!r} matches {total} ADM2 areas: {', '.join(listed)}{more}.",
            "Add --admin1 or pass a shapeID.",
        )
    return found.iloc[0]

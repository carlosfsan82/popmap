"""Named places through OpenStreetMap Nominatim.

Usage policy (shared free service): identifying User-Agent (net.py), at most one request per
second, every response cached, no bulk geocoding.
"""

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

import shapely.geometry

from popmap import net
from popmap.cache import default_cache
from popmap.errors import PlaceNotFoundError, PlaceResultOutOfRangeError
from popmap.regions.countries import kontur_codes
from popmap.regions.model import Region, slugify, to_multipolygon

log = logging.getLogger(__name__)

URL = "https://nominatim.openstreetmap.org/search"
CREDIT = "© OpenStreetMap contributors"
LICENSE = "Open Database License (ODbL) 1.0"
MIN_INTERVAL_S = 1.0
SHOWN_OTHERS = 4


def resolve_place(text: str, result: int = 1) -> Region:
    """The `result`-th (1-based) Nominatim result for `text` that has a polygon outline."""
    candidates = [
        f
        for f in _search(text).get("features", [])
        if (f.get("geometry") or {}).get("type") in ("Polygon", "MultiPolygon")
    ]
    if not candidates:
        raise PlaceNotFoundError(
            f"No outline found for {text!r}.", "Try a more specific name, --bbox, or --geojson."
        )
    if result > len(candidates):
        raise PlaceResultOutOfRangeError(
            f"--place-result {result}, but only {len(candidates)} candidates have outlines.",
            f"Use a number from 1 to {len(candidates)}.",
        )
    chosen = candidates[result - 1]
    props = chosen["properties"]
    log.info("Place: %s", _label(chosen))
    others = [(i, f) for i, f in enumerate(candidates, 1) if i != result][:SHOWN_OTHERS]
    if others:
        log.info("Other candidates (pick one with --place-result N):")
        for i, f in others:
            log.info("  %d. %s", i, _label(f))

    geometry = to_multipolygon(shapely.geometry.shape(chosen["geometry"]))
    geo_hash = hashlib.sha256(
        json.dumps(chosen["geometry"], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:16]
    osm = f"{props['osm_type']}/{props['osm_id']}"
    name = props.get("name") or props["display_name"].split(",")[0]
    return Region(
        name=name,
        kind="place",
        geometry=geometry,
        identity=f"osm:{osm}:{geo_hash}",
        countries=kontur_codes(geometry, name),
        boundary_source=f"OpenStreetMap via Nominatim ({osm}): {props['display_name']}",
        boundary_license=LICENSE,
        boundary_credit=CREDIT,
        show_default_title=True,
        slug=slugify(name),
    )


def _label(feature: dict[str, Any]) -> str:
    """display_name plus the kind of place, since a city and its county can share a name."""
    p = feature["properties"]
    kind = p.get("addresstype") or p.get("type")
    return f"{p['display_name']} ({kind})" if kind else p["display_name"]


def _search(text: str) -> Any:
    """The cached search response; a cache miss waits its turn under the rate limit."""
    params = {
        "q": text,
        "format": "geojson",
        "polygon_geojson": 1,
        "limit": 10,
        "accept-language": "en",
    }
    cache = default_cache()
    key = net.api_key(URL, params)
    if cache.get("places", key) is None:
        _wait_turn(cache.root / "nominatim.last")
    return net.get_json(URL, params, kind="places", key=key, cache=cache)


def _wait_turn(stamp: Path) -> None:
    """Sleep until MIN_INTERVAL_S has passed since the last request, then mark this one."""
    try:
        wait = stamp.stat().st_mtime + MIN_INTERVAL_S - time.time()
    except FileNotFoundError:
        wait = 0.0
    if wait > 0:
        time.sleep(min(wait, MIN_INTERVAL_S))  # cap guards against a stamp in the future
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()

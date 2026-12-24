"""--bbox WEST,SOUTH,EAST,NORTH (degrees) → Region."""

import shapely

from popmap.errors import InvalidBBoxError
from popmap.regions.countries import kontur_codes
from popmap.regions.model import Region, to_multipolygon

BBox = tuple[float, float, float, float]

_FORMAT = "--bbox must be WEST,SOUTH,EAST,NORTH in degrees, e.g. -74.3,40.4,-73.6,41.0."


def parse(text: str) -> BBox:
    """'W,S,E,N' → four floats. Raises InvalidBBoxError on the wrong count or a non-number."""
    parts = text.split(",")
    try:
        if len(parts) == 4:
            w, s, e, n = (float(p) for p in parts)
            return w, s, e, n
    except ValueError:
        pass
    raise InvalidBBoxError(f"Bad --bbox value {text!r}.", _FORMAT)


def region(box: BBox) -> Region:
    """A rectangle; WEST > EAST crosses the antimeridian and becomes two boxes."""
    w, s, e, n = box
    for label, value, limit in (
        ("WEST", w, 180),
        ("SOUTH", s, 90),
        ("EAST", e, 180),
        ("NORTH", n, 90),
    ):
        if not -limit <= value <= limit:  # also rejects nan
            raise InvalidBBoxError(
                f"{label} ({value}) must be between -{limit} and {limit}.", _FORMAT
            )
    if not s < n:
        raise InvalidBBoxError(f"SOUTH ({s}) must be less than NORTH ({n}).", _FORMAT)
    if w == e:
        raise InvalidBBoxError(f"WEST ({w}) and EAST ({e}) must differ.", _FORMAT)
    boxes = (
        [shapely.box(w, s, e, n)]
        if w < e
        else [shapely.box(w, s, 180, n), shapely.box(-180, s, e, n)]
    )
    geometry = to_multipolygon(boxes)
    text = f"{w!r},{s!r},{e!r},{n!r}"
    return Region(
        name=text,
        kind="bbox",
        geometry=geometry,
        identity=f"bbox:{text}",
        countries=kontur_codes(geometry, text),
        boundary_source=f"Bounding box {text}",
        boundary_license="Supplied by the user",
        boundary_credit=None,  # no boundary credit for user shapes (Req 13.4)
        show_default_title=False,  # the pipeline draws a title only with --title (Req 19.2)
        slug="bbox",
    )

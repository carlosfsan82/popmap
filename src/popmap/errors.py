"""User-facing errors. The CLI prints each one as a single line and exits with code 1."""


class PopmapError(Exception):
    """An error the user can fix: a message naming the problem and a hint for the fix."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        return f"{self.message} ({self.hint})" if self.hint else self.message


class RegionOptionError(PopmapError):
    """No region option, several region options, --admin* without --country, or half a size."""


class UnknownCountryError(PopmapError):
    """The --country value matches no country."""


class UnknownAdminAreaError(PopmapError):
    """No admin area matches the name."""


class AmbiguousAdminAreaError(PopmapError):
    """Several admin areas match the name."""


class AdminLevelMissingError(PopmapError):
    """geoBoundaries has no file at the requested level (HTTP 404)."""


class PlaceNotFoundError(PopmapError):
    """No Nominatim result has a polygon outline."""


class PlaceResultOutOfRangeError(PopmapError):
    """--place-result is larger than the number of polygon candidates."""


class InvalidGeoJSONError(PopmapError):
    """The GeoJSON file is unreadable, has no polygons, or is not in EPSG:4326."""


class InvalidBBoxError(PopmapError):
    """The --bbox value has the wrong count or out-of-range numbers."""


class PopulationDataMissingError(PopmapError):
    """A country the region touches has no Kontur Population file."""


class DownloadError(PopmapError):
    """Retries ran out, or a resource is neither cached nor reachable."""

    def __init__(self, message: str, hint: str = "", status: int | None = None) -> None:
        super().__init__(message, hint)
        self.status = status  # HTTP status when the server answered, e.g. 404


class EmptyRegionError(PopmapError):
    """No populated hexagons are left after selection."""


class InvalidCRSError(PopmapError):
    """pyproj rejects the --crs value."""


class MemoryBudgetError(PopmapError):
    """The estimated peak memory is above the budget."""


class StyleNotFoundError(PopmapError):
    """No style with that name or path."""


class StyleValidationError(PopmapError):
    """The style or an override fails validation."""


class StyleFileError(PopmapError):
    """The style file is missing or is not valid JSON."""


class StyleExistsError(PopmapError):
    """--save-style names a user style that already exists."""


class BuiltInStyleError(PopmapError):
    """A built-in style cannot be deleted."""


class FontError(PopmapError):
    """The --font file cannot be loaded."""

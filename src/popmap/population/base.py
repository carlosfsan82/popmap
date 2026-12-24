"""The population source interface. The gridder sees only these types, never a concrete source."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import numpy as np
import numpy.typing as npt

if TYPE_CHECKING:
    from popmap.regions.model import Region


@dataclass(frozen=True)
class DatasetInfo:
    name: str  # "Kontur Population"
    iso2: str
    release: str  # "2026-12-01"
    license: str  # from HDX license_title
    url: str


@dataclass(frozen=True)
class PopulationCells:
    ids: npt.NDArray[np.bytes_]  # S15 cell identifiers (H3 index strings for Kontur), sorted
    lon: npt.NDArray[np.float64]  # cell centers, EPSG:4326
    lat: npt.NDArray[np.float64]
    population: npt.NDArray[np.float64]  # > 0
    mean_cell_area_km2: float  # true area; h3.cell_area for Kontur
    datasets: tuple[DatasetInfo, ...]


class PopulationSource(Protocol):
    def releases(self, countries: Sequence[str]) -> tuple[DatasetInfo, ...]:
        """Newest release per country. Network or cache only, no data read."""
        ...

    def estimate_rows(self, region: "Region") -> int:
        """Upper bound on cells read, for the memory estimate."""
        ...

    def load(self, region: "Region") -> PopulationCells:
        """Cells for the region, without outlines. Raises PopulationDataMissingError."""
        ...

    def footprints(self, cells: PopulationCells) -> tuple[npt.NDArray[np.object_], str]:
        """(shapely Polygons, their CRS), one per cell, in cells.ids order."""
        ...

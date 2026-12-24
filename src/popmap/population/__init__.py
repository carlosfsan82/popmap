"""Population sources. Callers get one through default_source, never by importing kontur.py."""

from popmap.cache import Cache
from popmap.population.base import PopulationSource


def default_source(cache: Cache | None = None) -> PopulationSource:
    from popmap.population.kontur import KonturSource

    return KonturSource(cache)

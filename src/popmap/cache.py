"""Keyed file cache. Every write goes to `<final>.part` and is renamed into place when complete."""

import functools
import os
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from popmap.settings import CACHE_DIR


class Cache:
    """Files stored at `<root>/<kind>/<key>`. Kinds: api, boundaries, places, kontur, grids."""

    def __init__(self, root: Path) -> None:
        self.root = root
        # Leftovers from an interrupted write are never valid entries.
        for part in root.rglob("*.part"):
            part.unlink(missing_ok=True)

    def path(self, kind: str, key: str) -> Path:
        return self.root / kind / key

    def get(self, kind: str, key: str) -> Path | None:
        p = self.path(kind, key)
        return p if p.is_file() else None

    def put_bytes(self, kind: str, key: str, data: bytes) -> Path:
        with self.put_stream(kind, key) as f:
            f.write(data)
        return self.path(kind, key)

    @contextmanager
    def put_stream(self, kind: str, key: str) -> Iterator[BinaryIO]:
        """Yield a file to write. It becomes the entry only if the block exits cleanly."""
        final = self.path(kind, key)
        final.parent.mkdir(parents=True, exist_ok=True)
        tmp = final.with_name(final.name + ".part")
        try:
            with tmp.open("wb") as f:
                yield f
            os.replace(tmp, final)
        finally:
            tmp.unlink(missing_ok=True)  # no-op after a successful rename

    def info(self) -> dict[str, int]:
        """Bytes used per kind."""
        if not self.root.is_dir():
            return {}
        return {
            d.name: sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
            for d in sorted(self.root.iterdir())
            if d.is_dir()
        }

    def clear(self) -> int:
        """Delete every entry. Returns the bytes freed."""
        freed = sum(self.info().values())
        if self.root.is_dir():
            for d in self.root.iterdir():
                if d.is_dir():
                    shutil.rmtree(d)
                else:
                    d.unlink()
        return freed


@functools.cache
def default_cache() -> Cache:
    """The cache under the platformdirs cache directory, created once per run."""
    return Cache(CACHE_DIR)

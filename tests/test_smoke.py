"""One end-to-end render through the real pipeline, with a fake source and no network."""

import json
from pathlib import Path

import pytest
from PIL import Image

from conftest import FakeSource
from popmap import pipeline
from popmap.cache import Cache
from popmap.regions.model import Region, RegionRequest


def test_end_to_end(region: Region, tmp_path: Path) -> None:
    source = FakeSource()
    req = pipeline.RenderRequest(
        region=RegionRequest(),  # the region is already resolved; only all_parts is read
        canvas=pipeline.CanvasRequest(width=300, height=400),
        out=tmp_path / "out.png",
    )
    result = pipeline.render_region(region, req, source=source, cache=Cache(tmp_path / "cache"))

    with Image.open(result.png_path) as img:
        assert img.size == (300, 400)
    assert result.sidecar_path.exists()
    meta = json.loads(result.sidecar_path.read_text(encoding="utf-8"))
    assert meta["total_population"] == pytest.approx(source.cells.population.sum(), rel=1e-9)

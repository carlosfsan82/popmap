---
inclusion: always
---

# Technology

## Stack

- **Language:** Python 3.11 or newer.
- **Packaging:** a `pyproject.toml` project with a `src/` layout, managed with `uv`. The CLI entry point is `popmap`.
- **CLI:** Typer.
- **Geospatial:** geopandas with the pyogrio engine, shapely 2, pyproj, rasterio, h3.
- **Numerics and imaging:** numpy, scipy (`ndimage` for blur), Pillow.
- **HTTP:** httpx.
- **Config and validation:** pydantic for the style and settings models. Style files are JSON, read and written through pydantic (`model_validate_json`, `model_dump_json`), so no extra parsing library is needed. platformdirs for cache and config locations.
- **Testing:** pytest only.
- **Lint and types:** ruff for lint and format, mypy on `src/`.

Use current stable releases and pin them in a lockfile. Two version notes:

- Use the h3 **v4** API (`cell_to_latlng`, `cell_to_boundary`, `cell_area`). The v3 function names are different and many online examples still use them.
- Use geopandas 1.x, where pyogrio is the default engine.

Do not add other heavy dependencies (matplotlib, datashader, cartopy, GDAL command-line tools) without a reason stated in the design.

## Commands

```bash
uv sync                      # install
uv run popmap --help         # run the CLI
uv run pytest                # the test suite (offline, fast)
uv run ruff check . && uv run ruff format --check .
uv run mypy src
```

## Testing: keep it small

The maps are checked by eye at each phase checkpoint, and that is the main way this project is verified. Automated tests cover only the things that are hard to see in an image or easy to break without noticing:

1. **Population is conserved** when hexagons become a density grid: summing density × pixel area gives back the population of the selected hexagons, within a small tolerance. Test both rasterization cases.
2. **Background means zero:** a pixel is the background color if and only if its density is zero (glow off).
3. **Scales are monotonic:** a higher density never gets a lower value, for each scale type.
4. **Rendering is deterministic:** the same grid and style give byte-identical PNGs.
5. **Styles round-trip and validate:** every built-in preset loads; a style saved to JSON and loaded back is equal; a bad color, an unknown field, and too few stops are rejected.
6. **One end-to-end smoke test:** a tiny synthetic region and population source run through grid and render to a PNG file, with no network.

That is roughly a dozen tests, and the suite should run in well under a minute. Do not write tests for CLI argument parsing, logging, error message wording, simple data classes, or each validation rule. Do not use property-based testing or HTTP mocking libraries in this phase; the smoke test feeds a `Region` and a fake `PopulationSource` straight into the pipeline, so nothing needs mocking. Tests never touch the network. The real data services are exercised by hand at the checkpoints.

## Engineering rules

**Network**

- All downloads go through one HTTP module. It sets a descriptive `User-Agent`, streams large files to disk, retries transient failures with backoff, and writes to a temporary name before an atomic rename so an interrupted download never leaves a corrupt cache entry.
- Everything fetched is cached under the platformdirs cache directory and reused. A second run for the same region makes no network requests.
- Do not hard-code dataset download URLs. Discover them through each provider's API as described in `data-sources.md`, because file names carry release dates that change.

**Memory and speed**

- Country files can hold millions of hexagons. Read with a bounding-box filter (pyogrio `bbox=`) so only the needed part of a file is loaded. Avoid Python-level loops over hexagons; use vectorized numpy, shapely, and rasterio operations.
- Cache the expensive intermediate result, which is the projected density grid for a given region, dataset release, projection, and pixel size. Styling reads that grid. Changing only style options must not re-read the population file.
- A whole large country at the default output size should render on a laptop with 16 GB of RAM. If a render would exceed a sensible memory budget, fail early with a message that suggests a smaller output size.

**Correctness**

- Rendering is deterministic. No random numbers, no dependence on dictionary ordering or wall-clock time in the image.
- Be explicit about coordinate reference systems at every step. Never assume a GeoDataFrame's CRS; check it and convert.
- Density is people per km² of true ground area. Never use area measured in Web Mercator, which is badly distorted away from the equator.
  - `h3.cell_area` (true hexagon area) is used for two things: choosing between the footprint and aggregate rasterization cases, and the warning that hexagons will be clearly visible.
  - Density itself is the hexagon's population divided by the true ground area of the pixels it was drawn on. A pixel's ground area is `pixel_size² / areal scale factor`, with the scale factor from pyproj `get_factors` at the pixel center. This conserves population exactly, which `h3.cell_area` alone would not.
- Errors the user can act on (unknown place, no polygon for a place, download failure, invalid color, bad style file) are raised as typed exceptions and printed by the CLI as one clear message with a suggested fix, without a stack trace. Use a non-zero exit code.

**Style of code**

- Type hints on all public functions. Keep the numeric parts (scaling, color mapping, compositing) as small pure functions.
- Modules follow the layout in `structure.md`. The renderer must not import anything from the data-fetching modules; it receives a density grid and a style and returns an image.
- The `Style` pydantic model is the single source of truth for what a style is. Code works with `Style` objects; JSON appears only where styles are loaded or saved. A future web style editor will use the same model (including `Style.model_json_schema()`), so keep it free of CLI or file-path concerns.
- Log progress for slow steps (download, read, rasterize) to stderr. Keep stdout for the final output path so the tool can be scripted.

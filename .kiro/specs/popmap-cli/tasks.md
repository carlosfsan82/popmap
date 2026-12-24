# Implementation Plan

## Overview

Three phases, built in order. Each phase ends with a checkpoint that stops for a visual review. Tests appear only in the tasks named in `tech.md`'s testing section: rasterization (1.9), scaling and compositing (1.10, 3.7), styles (3.1, 3.2), and the smoke test (1.13). Every other task is verified by running it.

## Tasks

- [x] 1. Phase 1: a country, one style

  - [x] 1.1 Scaffold the project
    - Create `pyproject.toml` with a `src/` layout, managed by `uv`. Set Python ≥ 3.11 and the entry point `popmap = "popmap.cli:app"`. Add these dependencies: typer, geopandas ≥ 1, pyogrio, shapely ≥ 2, pyproj, rasterio, h3 ≥ 4, numpy, scipy, pillow, httpx, pydantic ≥ 2, platformdirs. Add pytest, ruff, and mypy as dev dependencies. Commit `uv.lock`.
    - Configure ruff (lint and format) and mypy for `src/`.
    - Create `errors.py` with a `PopmapError(message, hint)` base class and the error classes from the design's error table.
    - Create `settings.py` with the cache and config paths and all constants (canvas sizes, margin and band fractions, Part Rule values of 300 km and 10%, 8 GB memory budget, `GRID_FORMAT_VERSION`).
    - Create `cli.py` with the Typer app, the `render`, `styles`, and `cache` groups, and one handler that turns `PopmapError` into a single stderr line and exit code 1.
    - Verify with `uv run popmap --help`.
    - _Requirements: 14.12, 14.13_

  - [x] 1.2 Build the cache and the HTTP module
    - `cache.py`:
      - `Cache` with `path`, `get`, `put_bytes`, and `put_stream`. Writes go to a temporary `.part` file and finish with `os.replace`.
      - Leftover `.part` files are deleted at startup.
      - `info()` returns bytes per kind. `clear()` returns bytes freed.
    - `net.py`:
      - One `httpx.Client` with the popmap `User-Agent` and timeouts.
      - `get_json` and `download`, which stream to disk, can gunzip while streaming, and log progress to stderr every 5%.
      - 3 retries with 1, 2, and 4 s backoff on transport errors, timeouts, 429, and 5xx, honoring `Retry-After`.
      - `DownloadError` when the retries run out or a resource is neither cached nor reachable.
    - Verify by hand: download a small file twice and confirm the second call makes no request. Interrupt a large download with Ctrl-C and confirm that no final cache entry exists.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 4.1, 4.2, 4.4, 4.5_

  - [x] 1.3 Add the `cache info` and `cache clear` commands
    - `cache info` prints the cache path, the total size, and the size of each kind of entry.
    - `cache clear` deletes everything in the cache without a prompt, prints the space freed, and never touches the styles folder.
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [x] 1.4 Bundle Natural Earth and add country lookup
    - Add the Natural Earth 1:50m admin-0 countries layer to `assets/countries/` as a GeoPackage. Keep only `ADMIN`, `NAME`, `NAME_LONG`, `FORMAL_EN`, `NAME_EN`, `ISO_A2_EH`, `ISO_A3_EH`, `ADM0_A3`, and the geometry. Add a license note (public domain).
    - In `regions/countries.py`, add:
      - `lookup_country(text)` for ISO2, ISO3, or an English name, matched with NFKD normalization and casefolding.
      - `UnknownCountryError`, which lists up to 5 close matches from `difflib`.
      - `countries_touching(geom)`.
      - The `OVERSEAS` table as an empty placeholder. Task 2.6 fills it in.
    - Check by hand that `FRA`, `FR`, `France`, `NOR`, `Norway`, and `brasil`/`Brazil` resolve correctly, and that no `-99` code is ever returned.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.7_

  - [x] 1.5 Resolve countries through geoBoundaries
    - First, download one real gbOpen GeoJSON file. Confirm the feature property names (`shapeName`, `shapeID`, `shapeGroup`, `shapeType`, `shapeISO`) and record what you find in the design's table of live checks.
    - Add `RegionRequest` and `Region` to `regions/model.py`, using the fields in the design.
    - Add `geoboundaries.py`:
      - Fetch the API metadata and the GeoJSON through `net.py`. A 404 becomes `AdminLevelMissingError`.
      - Return the geometry as a MultiPolygon in EPSG:4326, after checking the CRS.
      - Record the source, the license, and a boundary credit only when the license requires attribution.
    - Add `resolver.resolve()` for the country case, with `identity = gb:{boundaryID}` and the display name taken from `boundaryName`.
    - _Requirements: 1.5, 1.6, 1.8, 13.3, 13.4_

  - [x] 1.6 Load Kontur population
    - Define the `PopulationSource` protocol, `DatasetInfo`, and `PopulationCells` in `population/base.py`.
    - Implement `KonturSource` in `population/kontur.py`:
      1. Find the dataset with HDX `package_search` using `fq=organization:kontur AND groups:{iso3}`.
      2. Keep resources whose name matches `^kontur_population_{ISO2}_(\d{8})\.gpkg(\.gz)?$` and pick the newest. If none match, raise `PopulationDataMissingError`.
      3. Download and gunzip the file into `kontur/{ISO2}_{date}.gpkg`.
      4. Read it with `pyogrio` and a `bbox` filter in EPSG:3857, checking the CRS.
      5. For every region kind except `country`, keep only cells whose center is inside the region.
      6. Compute the sampled mean `h3.cell_area`.
      7. Combine files by unique H3 index.
    - Add `estimate_rows()`, which uses `pyogrio.read_info`.
    - Verify with a short script that loads Brazil and prints the cell count and the total population.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7_

  - [x] 1.7 Implement the Part Rule
    - Write `geo/parts.py` with `select(region, cells, all_parts)`:
      - Project the Parts to Lambert azimuthal equal-area centered on the largest Part.
      - Find pairs of Parts within 300 km with an STRtree and group them into Clusters with `connected_components`.
      - Assign each cell to its nearest Part with `query_nearest`.
      - Keep the Clusters that hold at least 10% of the population, and drop cells 300 km or more from their nearest Part.
      - Return a `Selection` with the dropped Clusters.
    - Skip the rule for `geojson` and `bbox` regions and when `--all-parts` is given.
    - Add the `--all-parts` option to `render`.
    - Verify by printing the dropped Clusters for Brazil (Trindade and other islands dropped) and the USA (Alaska and Hawaii dropped).
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8_

  - [x] 1.8 Add projection choice and framing
    - `geo/projection.py`:
      - `lon_span_and_center`, which is antimeridian-aware.
      - `choose_crs`: UTM when the span is under 6°, otherwise Lambert azimuthal equal-area. `--crs` overrides it, and pyproj failures raise `InvalidCRSError`.
    - The `Frame` builder in `geo/rasterize.py`:
      - Canvas from orientation `auto` (the 1.2 width-to-height rule), `portrait`, `landscape`, or explicit `--width`/`--height`.
      - `--preview` divides each edge by 4.
      - Margin of 7% of the short edge and title band of 12% of the height.
      - One pixel size for both axes, centered, north up.
    - Add the `--crs`, `--orientation`, `--width`, `--height`, and `--preview` options. Giving only one of `--width` and `--height` raises an error.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.8, 9.9, 9.10, 9.11, 9.12_

  - [x] 1.9 Rasterize hexagons into a density grid
    - Add `DensityGrid` to `geo/rasterize.py`.
    - Compute ground area per pixel as `pixel_size² / areal_scale`, using pyproj `get_factors`.
    - Choose the case: footprint when the ground area of the center pixel is less than the mean cell area, aggregate otherwise.
    - Aggregate case: `bincount` of the cell centers.
    - Footprint case: rasterize label IDs in sorted ID order, then set density to population divided by the ground area of the covered pixels. A cell that covers no pixel falls back to the pixel containing its center.
    - Drop cells whose centers fall outside the frame and report their population.
    - Warn when a hexagon is 8 px or more wide.
    - Estimate memory with `rows × 520 + W × H × 48` and raise `MemoryBudgetError` above 8 GB before rasterizing.
    - Write the synthetic fixtures in `tests/conftest.py`: real H3 cells built with `grid_disk`, a square `geojson`-kind region, `FakeSource`, and an equal-area frame helper.
    - Write the tests in `tests/test_grid.py`: `test_conservation_aggregate`, `test_conservation_footprint` (including one cell that covers no pixel), and `test_unpopulated_pixels_are_zero`.
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.9, 14.14, 14.15_

  - [x] 1.10 Add log scaling, the OKLab colormap, and compositing
    - `render/scale.py`:
      - The `log` scale uses percentile clipping computed over populated pixels only.
      - Clamp `t` to the range 0 to 1, then apply gamma.
      - If the clip range is degenerate, set `t` to 1.
    - `render/colormap.py`: hex parsing, sRGB↔OKLab conversion, and a 4096-entry lookup table.
    - `render/compose.py` with `colorize`: populated pixels take a color from the lookup table, and zero pixels take the background color.
    - Hard-code the `mint` values in a temporary constant until Phase 3.
    - Write the tests in `tests/test_render.py`: `test_background_iff_zero`, `test_scale_monotonic` (parametrized, `log` only for now), and `test_render_deterministic`. The determinism test renders the same grid twice and compares the PNG bytes.
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9_

  - [x] 1.11 Draw the title block and the credit line
    - Bundle Bodoni Moda Regular (static TTF) with `OFL.txt` in `assets/fonts/`.
    - `render/typography.py`:
      - Measure tracked text and draw it one glyph at a time.
      - Two centered lines in the title band: the lead-in, then the name in capitals with 0.25 em tracking.
      - Sizes scale with the short edge.
      - Shrink the name until it fits, never wrapping it.
      - A credit line at the bottom margin.
    - Build the credit text: `Data: Kontur Population`, plus `· Boundary: …` when the boundary license requires it.
    - Add the `--title` option.
    - Check by rendering a long name, for example `--title "Democratic Republic of the Congo"`.
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 13.1, 13.2, 13.3, 13.4_

  - [x] 1.12 Wire the pipeline and the `render` command
    - `pipeline.render()`:
      1. Validate the options.
      2. Resolve the region.
      3. Estimate memory.
      4. Load the population.
      5. Select parts.
      6. Build the frame and the grid.
      7. Render.
      8. Write the PNG and sidecar atomically.
    - `pipeline.render_region()` for the smoke test.
    - Default output path `<slug>-<style>[-preview].png`, overwritten without asking.
    - Sidecar JSON and a PNG `iTXt` chunk with the fields from the design, with no timestamps or absolute paths.
    - Raise `EmptyRegionError` when no populated cells are left.
    - Print the total population on stderr and only the output path on stdout.
    - Log progress for each slow step.
    - Add `Examples:` to the `render` help text.
    - _Requirements: 4.3, 10.8, 13.5, 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8, 14.9, 14.10, 14.11, 14.13_

  - [x] 1.13 Write the end-to-end smoke test
    - Write `tests/test_smoke.py` with `test_end_to_end`. It runs `pipeline.render_region(region, req, source=FakeSource(), cache=Cache(tmp_path))` and checks three things: the PNG has the requested size, the sidecar exists, and the sidecar's `total_population` equals the fixture total. It uses no network.
    - _Requirements: 10.4, 14.1, 14.4_

  - [x] 1.14 Calibrate the memory estimate
    - Render Brazil and the United States at the default size. Record the peak RSS (`/usr/bin/time -l` on macOS).
    - Update the two constants in the memory estimate so it is a safe upper bound. Write the measured numbers in a comment.
    - Confirm that both renders stay below 8 GB.
    - _Requirements: 14.14, 14.15_

  - [x] 1.15 Update the documentation to match what was verified
    - In `.kiro/steering/data-sources.md`, record the 2026-12-01 release, the `kontur_population_{ISO2}_` match, the `groups:{iso3}` filter, the missing `.gz` in resource names, Nominatim's `accept-language=en`, and the geoBoundaries 404 for missing levels.
    - In `.kiro/steering/structure.md`, add `geo/parts.py`.
    - In `.kiro/steering/tech.md`, update the area rule to match the design.
    - In `README.md`, add usage, a statement that Kontur is a modeled grid rather than raw census data, and the attribution requirements for anyone publishing prints.
    - _Requirements: 13.5_

  - [x] 1.16 Checkpoint: Phase 1 review
    - Run `uv run pytest`, `uv run ruff check . && uv run ruff format --check .`, and `uv run mypy src`. All must pass.
    - Run `popmap render --country BRA` and compare the image with `docs/reference/brazil-mint.png`.
    - Run the same command again. Confirm in the stderr log that nothing is downloaded and no network request is made.
    - Run `popmap render --country BRA --preview` and `popmap cache info`.
    - Report the output paths, the population total, the dropped parts, and the run times. Then stop and wait for the user to review the image before starting Phase 2.

  - [x] 1.17 Reduce memory per hexagon
    - In `population/base.py`, change `PopulationCells` to plain arrays: `ids` as `S15`, `lon` and `lat` as float64, and `population`. Remove `centers`, `footprints`, and `footprint_crs`. Add `footprints(cells)` to the `PopulationSource` protocol.
    - In `population/kontur.py`:
      - Read each file in chunks of at most 500,000 rows. For each chunk, keep the IDs, the populations, and the center longitude and latitude, then drop the geometry.
      - Add `footprints(cells)`: read the rows again, keep those in `cells.ids`, and return the outlines in `cells.ids` order with their CRS.
    - In `geo/parts.py`, use `lon` and `lat`. Find the cells inside each Part with a bounding-box filter and `shapely.contains_xy`, and make Points only for the cells left outside every Part. The dropped Clusters for Brazil and the USA must not change.
    - In `geo/rasterize.py`, add `uses_footprints(frame, mean_cell_area_km2)`. `build_grid` takes the outlines as an argument and uses them only in the footprint case.
    - In `pipeline.py`, call `source.footprints` only when `uses_footprints` is true.
    - Update `FakeSource` in `tests/conftest.py` and the grid tests to the new types. Keep the same tests.
    - Measure peak RSS with `/usr/bin/time -l` for Brazil and the USA (full size and `--preview`), France (footprint case), Russia, and India. Set `BYTES_PER_ROW` and `BYTES_PER_PIXEL` in `settings.py` to the larger measured cost plus 25%, and record the numbers in a comment. Russia must render without `MemoryBudgetError`; its antimeridian handling is judged in task 2.7.
    - Write the new Brazil outputs to `brazil-mint-after.png` and `brazil-mint-preview-after.png` with `-o`. Do not overwrite `brazil-mint.png` or `brazil-mint-preview.png`. Compare their SHA-256 with the old files. They should be identical; explain any difference.
    - Run `uv run pytest`, ruff, and mypy. All must pass.
    - _Requirements: 10.4, 14.14, 14.15_

- [x] 2. Phase 2: any region

  - [x] 2.1 Enforce exactly one region option
    - Validate that exactly one of `--country`, `--place`, `--geojson`, and `--bbox` is given, and that `--admin1`/`--admin2` come with `--country`. Otherwise raise `RegionOptionError`, naming the options.
    - _Requirements: 15.1, 15.2, 15.3, 15.4_

  - [x] 2.2 Resolve states, provinces, counties, and districts
    - Add `--admin1` and `--admin2`. Fetch the ADM1 or ADM2 file for the country.
    - Match names on `shapeName` with accents removed and case ignored. An exact `shapeID` match wins.
    - Restrict ADM2 matches to the given ADM1 by `point_on_surface`.
    - Errors:
      - `UnknownAdminAreaError` with up to 5 close names.
      - `AmbiguousAdminAreaError`, listing each match with its `shapeID` and its containing ADM1.
      - `AdminLevelMissingError` on a 404.
    - Set the identity to `gb:{boundaryID}:{shapeID}` and the slug to `<admin1>-<admin2>`.
    - _Requirements: 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.9_

  - [x] 2.3 Resolve named places through Nominatim
    - Write `regions/nominatim.py`:
      - Query with `format=geojson`, `polygon_geojson=1`, `limit=10`, and `accept-language=en`. Cache every response.
      - Allow at most one request per second, using a timestamp file in the cache.
      - Keep only Polygon and MultiPolygon results. Choose the one given by `--place-result N`, defaulting to 1.
      - Print the chosen `display_name` and up to 4 other numbered candidates on stderr.
      - Raise `PlaceNotFoundError` or `PlaceResultOutOfRangeError`.
      - Use the English `name` as the display name. Credit `© OpenStreetMap contributors`.
    - _Requirements: 13.3, 17.1, 17.2, 17.3, 17.4, 17.5, 17.6, 17.7, 17.8, 17.9, 17.10_

  - [x] 2.4 Read GeoJSON files
    - Add `--geojson PATH`, which accepts a Polygon, a MultiPolygon, a Feature, or a FeatureCollection.
    - Dissolve the shapes with `union_all` and fix them with `make_valid`.
    - Reject points, lines, empty files, unreadable files, and coordinates out of range with `InvalidGeoJSONError`.
    - The display name comes from the file name. The identity is a hash of the file contents.
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5, 18.6_

  - [x] 2.5 Parse bounding boxes
    - Add `--bbox W,S,E,N`. Validate the count and the ranges, and that S is less than N. Raise `InvalidBBoxError`.
    - When W is greater than E, split the box into two polygons at the antimeridian.
    - Without `--title`, draw no title block.
    - _Requirements: 19.1, 19.2, 19.3, 19.4, 19.5_

  - [x] 2.6 Support regions that span several countries
    - For `place`, `geojson`, and `bbox` regions, find the countries by intersecting the region with the Natural Earth layer.
    - Fill in the `OVERSEAS` table and check every entry against HDX (`groups:{iso3}` for GF, GP, MQ, RE, YT, PR, GU, VI, AS, MP). Apply the table to all region kinds.
    - Load every country's file and add the populations of rows that share an H3 index (each file holds only its own share of a border hexagon; confirmed against Kontur's global file).
    - Raise `PopulationDataMissingError` for any country that has no Kontur file.
    - Record every file used in the sidecar.
    - A region that touches no country raises `EmptyRegionError`.
    - _Requirements: 20.1, 20.2, 20.3, 20.4, 20.5, 20.6, 20.7_

  - [x] 2.7 Handle regions that cross the antimeridian
    - Make the longitude span and center antimeridian-aware in projection choice and framing.
    - Read Kontur files with two bounding boxes, one on each side of the antimeridian.
    - Verify that `popmap render --country FJI` comes out as one piece, and that `popmap render --country RUS --preview` keeps Chukotka attached.
    - _Requirements: 21.1, 21.2, 21.3_

  - [x] 2.8 Checkpoint: Phase 2 review
    - Run `uv run pytest`, ruff, and mypy. All must pass.
    - Run each of these commands:
      - `popmap render --country USA --admin1 Alabama` (expect portrait)
      - `popmap render --country USA --admin1 "North Carolina"` (expect landscape)
      - `popmap render --place "Lisbon, Portugal"` (expect the warning about visible hexagons)
      - `popmap render --bbox -74.3,40.4,-73.6,41.0 --title "New York"`
      - `popmap render --geojson <shape crossing a national border> --title "..."`. Use a shape that covers the Basel tri-border area or the Detroit–Windsor area. Confirm that the sidecar lists more than one Kontur file.
    - Also try a few failure cases: an unknown admin name, an ambiguous admin2 such as `--admin2 Washington` without `--admin1`, and a `--bbox` with south greater than north.
    - Report the orientation, the population total, and the countries loaded for each command. Then stop and wait for the user to review the images before starting Phase 3.

- [ ] 3. Phase 3: the style system

  - [ ] 3.1 Define the Style model
    - Write `styles/model.py`:
      - `Style`, `Glow`, `Title`, and `Credit` with `extra="forbid"` and `frozen=True`, the fields in the order of the table in `visual-style.md`, the defaults, the ranges, and a field description for each.
      - A color regex, `stops` limited to 2 to 9 entries, and a validator requiring `clip_percentiles` to satisfy 0 ≤ low < high ≤ 100.
      - `to_json` (indented) and `from_json`.
    - The model has no imports from the CLI or the file-handling code.
    - Write the tests in `tests/test_styles.py`: `test_round_trip`, `test_rejects_bad_color`, `test_rejects_unknown_field`, and `test_rejects_too_few_stops`.
    - _Requirements: 22.1, 22.2, 22.3, 22.4, 22.5, 22.6, 22.8, 22.9, 22.10_

  - [ ] 3.2 Add the built-in presets
    - Write `mint.json`, `ember.json`, `ink.json`, `ocean.json`, and `dusk.json` in `styles/presets/` with the values in `visual-style.md`. Save each one with `Style.to_json` so the field order is canonical.
    - Replace the hard-coded `mint` constant from Phase 1 with the preset.
    - Add `test_presets_load` to `tests/test_styles.py`.
    - _Requirements: 23.1, 23.2, 23.3, 23.4_

  - [ ] 3.3 Resolve a style by name or path
    - Write `styles/store.py` with `resolve(ref)`:
      - A value that ends in `.json` or contains a path separator is loaded as a file.
      - Otherwise look for a user style first, then a built-in.
      - Raise `StyleNotFoundError` (listing the names), `StyleFileError`, or `StyleValidationError` (field path and message).
    - Add `--style` to `render`. The default is `mint`.
    - _Requirements: 22.7, 24.1, 24.2, 24.3, 24.4, 24.5_

  - [ ] 3.4 Add style overrides on the command line
    - Add `--background`, `--stops`, `--scale`, `--clip`, `--gamma`, `--glow`, `--title-color`, `--lead-in-color`, and `--credit-color`.
    - `apply_overrides` merges dotted keys into the base style and validates the result once.
    - Invalid values raise an error that names the option.
    - The sidecar records the Effective_Style.
    - _Requirements: 25.1, 25.2, 25.3, 25.4, 25.5_

  - [ ] 3.5 Add `--save-style`
    - Check the name and existence before rendering. Raise `StyleExistsError` with a hint to run `styles delete`.
    - Save the Effective_Style with its `name` set to NAME, written atomically to the user styles folder.
    - Built-in names are allowed and hide the built-in.
    - _Requirements: 26.1, 26.2, 26.3, 26.4, 26.5_

  - [ ] 3.6 Add `styles list`, `styles show`, and `styles delete`
    - `list` shows the name, the description, and the origin (`builtin`, `user`, or `user (overrides builtin)`).
    - `show` prints the canonical JSON on stdout.
    - `delete` removes user styles only. Raise `BuiltInStyleError` or `StyleNotFoundError` otherwise.
    - Add `Examples:` to the help text.
    - _Requirements: 27.1, 27.2, 27.3, 27.4, 27.5, 14.13_

  - [ ] 3.7 Add the quantile and linear scales
    - Add `quantile` (mid-rank, ignoring the clip values) and `linear` (percentile clip) to `render/scale.py`, applying gamma after scaling.
    - Extend the parameters of `test_scale_monotonic` to `log`, `quantile`, and `linear`.
    - _Requirements: 28.1, 28.2, 28.3, 28.4, 28.5_

  - [ ] 3.8 Add glow
    - Write `render/effects.py` with `glow()`:
      - Threshold on `t`.
      - Blur with `scipy.ndimage.gaussian_filter`, with sigma equal to the radius times the long edge.
      - Screen-blend the result at the given strength.
    - Strength 0 returns the input unchanged.
    - Apply glow after `colorize` in `compose.render`. It never reads `density`.
    - _Requirements: 29.1, 29.2, 29.3_

  - [ ] 3.9 Add title and credit controls
    - Add `--no-title`, `--lead-in`, `--title-position top|bottom`, and `--no-credit` as style overrides.
    - Add `--font PATH`. A font that fails to load raises `FontError`.
    - With the title off, the map uses the title band.
    - A bottom title sits above the credit line.
    - An empty lead-in hides that line.
    - The sidecar always keeps the attribution.
    - _Requirements: 30.1, 30.2, 30.3, 30.4, 30.5, 30.6, 30.7, 30.8_

  - [ ] 3.10 Cache the density grid
    - In `pipeline.py`:
      - Build the grid key from the Region identity, `all_parts`, the (ISO2, release) list from the cached HDX metadata, the `--crs` value or `auto`, the canvas options, the preview flag, whether a title band is reserved, and `GRID_FORMAT_VERSION`.
      - Store the grid as `grids/<key>.npz` with `savez_compressed`, written atomically, including the JSON header.
      - On a cache hit, skip reading the Kontur file, the Part Rule, and rasterizing.
      - A corrupt grid file is deleted with a warning and rebuilt.
    - _Requirements: 31.1, 31.2, 31.3, 31.4, 31.6_

  - [ ] 3.11 Checkpoint: Phase 3 review
    - Run `uv run pytest` (about 12 tests, under a minute), ruff, and mypy. All must pass.
    - Run `popmap render --country USA --admin1 Alabama --style ember` and compare the image with `docs/reference/alabama-ember.png`.
    - Run `popmap render --country BRA --style <s>` for each of `mint`, `ember`, `ink`, `ocean`, and `dusk`.
    - Run these style commands in order:
      - `popmap render --country JPN --style ember --background "#000000" --stops "#1B1B3A,#693668,#A74482,#F84AA7,#FF3562" --save-style neon`
      - `popmap render --country JPN --style neon --no-title --no-credit`
      - `popmap styles show neon > ./my-styles/neon-v2.json`
      - `popmap render --country JPN --style ./my-styles/neon-v2.json`
      - `popmap styles list`
      - `popmap styles delete neon`
    - Time a restyle of a cached region at the default size, for example the second Brazil preset. Report the time against the 10 s target.
    - Then stop and wait for the user to review the images.
    - _Requirements: 31.5_

## Notes

- The checkpoint commands need internet access. The test suite does not.
- The first render of any US region downloads the US Kontur file, about 295 MB compressed.
- The preset colors and title font sizes are starting values. Tune them at the checkpoints by editing the preset JSON files and the size constants in `typography.py`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.4"] },
    { "id": 2, "tasks": ["1.3", "1.5", "1.6"] },
    { "id": 3, "tasks": ["1.7", "1.8"] },
    { "id": 4, "tasks": ["1.9"] },
    { "id": 5, "tasks": ["1.10", "1.11"] },
    { "id": 6, "tasks": ["1.12"] },
    { "id": 7, "tasks": ["1.13", "1.14", "1.15"] },
    { "id": 8, "tasks": ["1.16"] },
    { "id": 9, "tasks": ["1.17"] },
    { "id": 10, "tasks": ["2.1"] },
    { "id": 11, "tasks": ["2.2", "2.3", "2.4", "2.5"] },
    { "id": 12, "tasks": ["2.6"] },
    { "id": 13, "tasks": ["2.7"] },
    { "id": 14, "tasks": ["2.8"] },
    { "id": 15, "tasks": ["3.1"] },
    { "id": 16, "tasks": ["3.2", "3.7", "3.8", "3.10"] },
    { "id": 17, "tasks": ["3.3"] },
    { "id": 18, "tasks": ["3.4", "3.6"] },
    { "id": 19, "tasks": ["3.5", "3.9"] },
    { "id": 20, "tasks": ["3.11"] }
  ]
}
```

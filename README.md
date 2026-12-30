# popmap

popmap is a command-line tool that makes minimalist population density posters. You name a country and get a print-quality PNG that shows where people live there, and nothing else: no borders, labels, or legend. Only a short title and a small credit line are drawn as text.

The two posters in `docs/reference/` are the visual targets.

## Install

You need Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run popmap --help
```

## Usage

```bash
# A whole country, by ISO2, ISO3, or English name
uv run popmap render --country BRA
uv run popmap render --country "United States"

# A quick, quarter-size render to check framing
uv run popmap render --country BRA --preview

# Keep far-flung islands and territories (dropped by default, see below)
uv run popmap render --country USA --all-parts

# Your own title text (drawn in capitals)
uv run popmap render --country COD --title "Democratic Republic of the Congo"

# Canvas shape and size
uv run popmap render --country NOR --orientation landscape -o norway.png
uv run popmap render --country BRA --width 2400 --height 3200

# Your own projection, any CRS that pyproj accepts
uv run popmap render --country BRA --crs EPSG:5880

# The download cache
uv run popmap cache info
uv run popmap cache clear
```

Notes on the options:

- `--orientation` is `auto` by default. Wide regions get a 4500 × 3600 landscape canvas and the rest get a 3600 × 4500 portrait canvas. `--width` and `--height` must be given together and set an exact size.
- By default, popmap drops small parts of a country that are far from the main land, such as Trindade for Brazil or Alaska and Hawaii for the USA. A group of parts is kept when it holds at least 10% of the population. `--all-parts` keeps everything.
- `cache clear` deletes all downloaded data without asking. The next render downloads it again.

States, counties, cities, custom GeoJSON shapes, and bounding boxes (`--admin1`, `--admin2`, `--place`, `--geojson`, `--bbox`) come in Phase 2. Style presets and custom colors (`--style`, `--stops`, `--glow`, and others) come in Phase 3. Until then every render uses the `mint` style.

## What gets written

Each render writes two files in the current folder, or next to the `-o` path:

- `<region>-<style>.png`, for example `brazil-mint.png`. A preview adds `-preview`. An existing file is overwritten.
- `<region>-<style>.json`, a sidecar with the data sources and their licenses, the region, the projection, the pixel size, the style, and the total population. The same text is stored inside the PNG.

The output path is printed on stdout. Progress, warnings, and the total population go to stderr.

The same command on the same cached data gives a byte-identical image. Downloads are cached, so a second run for the same country makes no network requests. The first render of a large country takes a while: the US population file alone is about 295 MB.

## About the data

The population data is [Kontur Population](https://data.humdata.org/organization/kontur), from the Humanitarian Data Exchange. **It is a modeled grid, not raw census data.** Kontur estimates how many people live in each hexagon from census counts, satellite-detected settlement (the Global Human Settlement Layer and Meta's High Resolution Settlement Layer), building footprints, and land cover. It then scales the totals to official population figures. Please do not describe these maps as "census data".

Country outlines come from [geoBoundaries](https://www.geoboundaries.org/). They are used to frame the map, not to draw it.

## Known limitation

Kontur hexagons are about 0.7 km² each. Country and state maps look sharp. Maps of small regions such as cities look coarse, because each hexagon becomes a visible patch. popmap warns when this will happen and still renders. A finer dataset is planned for a later phase.

## Attribution for published prints

If you publish, share, or sell a poster, you must credit the data. By default the image has a credit line at the bottom, and the sidecar JSON always has the full attribution.

| Source | License | What to do |
|---|---|---|
| Kontur Population | Creative Commons Attribution (CC BY) | Credit "Kontur Population". Always required. |
| geoBoundaries | Varies per boundary, given in the sidecar (for example CC BY 3.0 IGO for Brazil, CC0 for France, public domain for the USA) | Credit geoBoundaries and the original source when the license asks for it. popmap adds it to the credit line in that case. |
| OpenStreetMap Nominatim (Phase 2, for `--place`) | Open Database License | Credit "© OpenStreetMap contributors". |
| Natural Earth (bundled country lookup) | Public domain | No credit needed. |
| Bodoni Moda (bundled title font) | SIL Open Font License 1.1, see `src/popmap/assets/fonts/OFL.txt` | No credit needed on the image. Keep the license file if you redistribute the font. |

## Development

```bash
uv run pytest                                          # offline test suite
uv run ruff check . && uv run ruff format --check .    # lint and format
uv run mypy src                                        # types
```

The project rules are in `.kiro/steering/` and the spec is in `.kiro/specs/popmap-cli/`.

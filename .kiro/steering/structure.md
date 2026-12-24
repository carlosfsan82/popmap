---
inclusion: always
---

# Project structure

```text
popmap/
├── pyproject.toml
├── README.md
├── docs/
│   └── reference/              # the two example posters (visual targets)
├── src/popmap/
│   ├── __init__.py
│   ├── cli.py                  # Typer app: render, styles, cache commands
│   ├── pipeline.py             # orchestrates region → data → grid → image
│   ├── errors.py               # typed, user-facing exceptions
│   ├── settings.py             # cache/config paths, defaults
│   ├── net.py                  # the single HTTP download module
│   ├── cache.py                # keyed file cache, atomic writes
│   ├── regions/
│   │   ├── model.py            # RegionRequest (what the user asked for), Region (resolved)
│   │   ├── resolver.py         # RegionRequest → Region
│   │   ├── geoboundaries.py    # countries, states, counties
│   │   ├── nominatim.py        # named places such as cities
│   │   └── countries.py        # bundled low-res country lookup (which countries a shape touches)
│   ├── population/
│   │   ├── __init__.py         # default_source(): the one way to get a source
│   │   ├── base.py             # PopulationSource protocol + PopulationCells type
│   │   └── kontur.py           # Kontur Population via HDX
│   ├── geo/
│   │   ├── parts.py            # Part Rule: drop far-flung islands and territories
│   │   ├── projection.py       # choose a projection for a region
│   │   └── rasterize.py        # cells + region + projection → DensityGrid
│   ├── render/
│   │   ├── scale.py            # density → 0..1 (log, quantile, linear)
│   │   ├── colormap.py         # 0..1 → RGB from color stops
│   │   ├── effects.py          # glow
│   │   ├── typography.py       # title block, letter-spaced text
│   │   └── compose.py          # DensityGrid + Style → PIL image
│   ├── styles/
│   │   ├── model.py            # Style (pydantic), the single source of truth
│   │   ├── store.py            # load presets and user styles, save, list, delete
│   │   └── presets/            # one .json file per built-in style
│   └── assets/
│       ├── fonts/              # bundled open-license title font + its license
│       └── countries/          # bundled low-res country polygons + license note
└── tests/
    ├── conftest.py             # synthetic fixtures
    ├── test_grid.py            # population conservation, background means zero
    ├── test_render.py          # scale monotonicity, determinism
    ├── test_styles.py          # presets load, JSON round-trip, rejection of bad styles
    └── test_smoke.py           # one end-to-end render, no network
```

## Module boundaries

The pipeline has four main stages, plus the Part Rule between Load and Grid. Each stage depends only on the data type handed to it by the stage before.

| Stage | Input | Output | Lives in |
|---|---|---|---|
| Resolve | `RegionRequest` | `Region`: polygon in EPSG:4326, display name, country codes it touches, source and license | `regions/` |
| Load | `Region` | `PopulationCells`: H3 indexes and populations inside the region, plus dataset name and release date | `population/` |
| Select parts | `Region`, `PopulationCells` | `Selection`: kept geometry, kept cells, dropped clusters. Skipped for `--geojson`, `--bbox`, and `--all-parts` | `geo/parts.py` |
| Grid | `PopulationCells`, `Region`, output size | `DensityGrid`: 2D float array of people per km², with projection and pixel size, zero where unpopulated | `geo/` |
| Render | `DensityGrid`, `Style`, title text | PIL image | `render/` |

Rules that follow from this:

- `render/` and `styles/` never import from `regions/`, `population/`, or `net.py`.
- `population/base.py` defines the interface. Nothing outside `population/` imports `kontur.py` directly; callers use `population.default_source()`, so other sources can be added later.
- `cli.py` only parses arguments, calls `pipeline.py` or `styles/store.py`, and prints. No geospatial or imaging logic in it.
- `pipeline.py` is the only place that knows the stage order and the grid cache.

## Naming and conventions

- Modules and functions in `snake_case`, classes in `PascalCase`, CLI options in `--kebab-case`, style and JSON fields in `snake_case`.
- Built-in style files are named after the style: `presets/mint.json` defines the style `mint`.
- User styles are saved as JSON to the platformdirs config directory under `styles/`. A user style with the same name as a built-in takes precedence, and `popmap styles list` shows which is which.
- Cache keys are built from the inputs that affect the result (for a grid: region identity, dataset release, projection, pixel dimensions). Never key on a display name alone.

## Tests

The suite is deliberately small; see the testing section of `tech.md` for exactly what it covers. Fixtures are synthetic and built in code: a handful of H3 cells with known populations, a simple polygon region, and a fake `PopulationSource` that returns those cells. No real dataset files are committed to the repository.

# Design Document

## Overview

popmap is a Typer command-line tool. It runs four stages in a fixed order: Resolve → Load → Grid → Render. Each stage takes the data type produced by the stage before. `pipeline.py` is the only module that knows this order and the grid cache. The renderer receives a `DensityGrid` and a `Style` and returns a PIL image. It never imports data-fetching code.

The steering files already fix the stack and the module layout. This document records the decisions they leave open, the results of the live service checks, and the exact rules the requirements refer to.

### Key decisions

| Decision | Choice | Why |
|---|---|---|
| Hexagons for `--country` | Every hexagon in the country's Kontur file. The geoBoundaries outline is used only for framing, orientation, and the Part Rule. | Some geoBoundaries outlines are coarse. France's has one vertex every 2 km. Clipping against it would drop dense coastal hexagons. (Requirement 6.3) |
| Far-flung parts | Part Rule: Clusters of Parts linked by gaps under 300 km. Keep the Clusters that hold at least 10% of the population. | A rule based only on distance drops peninsular Malaysia. (Requirement 7) |
| Footprint case density | Burn hexagon labels into the canvas. Each covered pixel gets `population / ground area of the pixels that hexagon covers`. | Conserves population exactly, even when a hexagon covers only one or two pixels or none at all. See "Deviation from tech.md" below. |
| Pixel ground area | `pixel_size² / areal_scale`, using the projection's areal scale factor at the pixel center. | Correct for UTM, for Lambert azimuthal equal-area (scale 1), and for any `--crs`, including distorting ones. |
| Memory per hexagon | `PopulationCells` holds plain arrays: `S15` IDs, float64 `lon` and `lat`, and float64 population. Hexagon outlines are not kept in memory. The source returns them through `footprints()`, only for the kept cells and only in the footprint case. Files are read in chunks. | Phase 1 measured about 1.3 KB per hexagon, mostly Shapely objects. The USA used 5.9 GB, and any country above about 4.4 million hexagons would have been refused (Requirement 14.14). |
| Grid extent | The grid covers the map frame: the canvas minus the title band, plus one margin that overlaps the band's inner edge, so the map starts right at the band. The frame is symmetric, so the title's position does not change the grid. | Switching the title between top and bottom reuses the cached grid. |
| Color mapping | 4096-entry lookup table built in OKLab. | Fast and deterministic. The quantization is invisible. |
| Cache format | `.npz` (numpy, compressed) plus a JSON header inside it. | No new dependency. Zeros compress well. |
| Overseas territories | A small explicit table in `regions/countries.py` maps a country to its territories that have separate Kontur files. | French Guiana, Réunion, Puerto Rico, and others have their own Kontur files. Natural Earth includes some of them inside their parent country. |

### Deviation from tech.md (please confirm)

`tech.md` says density uses true hexagon area from `h3.cell_area`. This design uses `h3.cell_area` for two things: choosing between the two rasterization cases, and the warning about visible hexagons. Density itself is the hexagon's population divided by the true ground area of the pixels it was drawn on. The two agree to within one pixel's area per hexagon. Only the second one conserves population exactly, and Requirement 10.4 asks for conservation. Web Mercator area is never used, which is the point of the rule in `tech.md`. Requirements 6.6 and 10.2 were updated to match.

### Changes to the approved requirements

- **6.6:** reworded to the area rule described above.
- **10.2:** states the density formula for the footprint case.
- **20.2:** a `--country`, `--admin1`, or `--admin2` region also loads the separate Kontur file of an overseas territory when the region polygon reaches it. Otherwise `--country USA --all-parts` would draw Puerto Rico empty, if geoBoundaries includes it.
- **20.4:** rows that share an H3 index are added instead of counted once, because each country file holds only its own share of a border hexagon (confirmed with the user in task 2.6).
- **31.1:** the grid key names "whether a title band is reserved" instead of the Map_Area.
- **New 10.9:** a hexagon whose center falls outside the map frame is dropped with a warning.

### Live service checks (December 2026)

| Service | Request | Result | Difference from `data-sources.md` |
|---|---|---|---|
| HDX CKAN | `package_search?fq=organization:kontur AND groups:bra` | Two datasets: `kontur-population-brazil` and `kontur-boundaries-brazil`. Resources have `name` such as `kontur_population_BR_20261201.gpkg` and `url` ending `.gpkg.gz`. Dataset license: `cc-by`, "Creative Commons Attribution International (CC BY)". | The newest release is **2026-12-01**, not 2023-11-01. Matching on `_BR_` alone also matches `kontur_boundaries_BR_…`, so the match must use `kontur_population_{ISO2}_`. The resource `name` has no `.gz`. Filtering with `groups:<iso3 lowercase>` works. Searching on `res_name` does not. |
| HDX CKAN | `package_show?id=kontur-population-united-states-of-america` | US file: 294,684,955 bytes compressed. Three releases. | None. |
| HDX CKAN | search "French Guiana" | `kontur-population-french-guiana` exists. | Overseas territories have separate Kontur files. |
| geoBoundaries | `gbOpen/BRA/ADM0/` | Fields include `boundaryID`, `boundaryName`, `boundaryLicense`, `boundarySource`, `gjDownloadURL`, `simplifiedGeometryGeoJSON`. BRA license: CC BY 3.0 IGO. | None. |
| geoBoundaries | `gbOpen/FRA/ADM0/` | 554,364 km², 3,492 vertices, CC0. | This is metropolitan France only, with a coarse outline. |
| geoBoundaries | `gbOpen/USA/ADM2/` | 3,233 units, public domain, Census TIGER. | None. |
| geoBoundaries | `gbOpen/LIE/ADM3/` | HTTP 404. | A missing level is reported as 404. |
| geoBoundaries | the GeoJSON file itself (`LIE/ADM1`, then `BRA`, `FRA`, `USA`, `XKX` ADM0) | A FeatureCollection with a `crs` member set to `urn:ogc:def:crs:OGC:1.3:CRS84`. pyogrio reports it as EPSG:4326. Feature properties: `shapeName`, `shapeISO`, `shapeID`, `shapeGroup`, `shapeType`, all strings. Geometries are Polygon or MultiPolygon. Served as `application/octet-stream`. Licenses: BRA CC BY 3.0 IGO, FRA CC0, USA "Public Domain", XKX CC BY-SA 2.0. The USA ADM0 outline reaches from -179.1° to 179.8° longitude (Aleutians, already split at ±180) and includes the territories. | Confirmed. Kosovo is `XKX` in geoBoundaries but `KOS` in Natural Earth, so `countries.py` maps it (HDX uses `xkx` too). An ADM0 `shapeID` is not needed; the identity uses `boundaryID`. |
| Nominatim | `search?q=Lisbon, Portugal&format=geojson&polygon_geojson=1` | FeatureCollection with a `licence` field. Feature properties: `osm_type`, `osm_id`, `name`, `display_name`, `category`, `type`, `addresstype`, `importance`. Has `bbox`. First result is the city polygon. | `name` is "Lisboa" unless `accept-language=en` is sent. With it, the name is "Lisbon". |
| HDX CKAN | `package_search?fq=organization:kontur AND groups:{iso3}` for GUF, GLP, MTQ, REU, MYT, PRI, GUM, VIR, ASM, MNP, and XKX (task 2.6) | Each returns its own `kontur-population-…` dataset with `kontur_population_{ISO2}_20261201.gpkg` (GF, GP, MQ, RE, YT, PR, GU, VI, AS, MP, XK). `groups:kos` returns nothing. | Kosovo's HDX group is `xkx`, not Natural Earth's `KOS`; `countries.py` maps `KOS` to `XKX` for both geoBoundaries and HDX. |
| HDX / Kontur files | CH, DE, and FR files around Basel, compared with the global `kontur_population_20261201_r4` file (task 2.6) | Hexagons that cross a border appear in each neighbor's file with different populations. Adding them up gives the global r4 totals exactly (Basel 915,723, Strasbourg 860,982, Konstanz 479,326); keeping one row undercounts by up to 2.6%. | Each country file holds only its own share of a border hexagon. Rows that share an H3 index are added, not deduplicated (Requirement 20.4). |
| Natural Earth | not called (it is bundled) | — | The task that bundles it checks France, Norway, and their `-99` codes by hand. |

## Architecture

```mermaid
flowchart LR
    CLI[cli.py<br/>parse, print] --> P[pipeline.py]
    P --> R[regions/resolver.py]
    R --> GB[regions/geoboundaries.py]
    R --> NM[regions/nominatim.py]
    R --> NE[regions/countries.py]
    P --> L[population/base.py<br/>PopulationSource]
    L -.implements.-> K[population/kontur.py]
    P --> PS[geo/parts.py<br/>Part Rule]
    P --> PR[geo/projection.py]
    P --> RS[geo/rasterize.py]
    P --> C[cache.py]
    P --> RD[render/compose.py]
    RD --> SC[render/scale.py]
    RD --> CM[render/colormap.py]
    RD --> FX[render/effects.py]
    RD --> TY[render/typography.py]
    P --> ST[styles/store.py]
    ST --> SM[styles/model.py]
    GB --> N[net.py]
    NM --> N
    K --> N
    N --> C
```

`geo/parts.py` is a new file that `structure.md` does not list. It holds the Part Rule, which runs between Load and Grid. Everything else follows `structure.md`.

### Pipeline stages

| Stage | Function | Input | Output |
|---|---|---|---|
| Resolve | `resolver.resolve(request)` | `RegionRequest` | `Region` |
| Load | `source.load(region)` | `Region` | `PopulationCells` |
| Select parts | `parts.select(region, cells)` | `Region`, `PopulationCells` | `Selection` (kept geometry, kept cells, dropped clusters) |
| Grid | `rasterize.build_grid(selection, frame, footprints)` | `Selection`, `Frame`, outlines from `source.footprints` (footprint case only) | `DensityGrid` |
| Render | `compose.render(grid, style, text)` | `DensityGrid`, `Style`, `TitleText` | `PIL.Image` |

### Cold-cache render

```mermaid
sequenceDiagram
    participant U as User
    participant CLI as cli.py
    participant P as pipeline
    participant R as resolver
    participant N as net (cache)
    participant K as KonturSource
    participant G as geo
    participant D as render
    U->>CLI: popmap render --country BRA
    CLI->>P: render(RenderRequest)
    P->>R: resolve(RegionRequest)
    R->>R: Natural Earth lookup → BR / BRA
    R->>N: GET geoBoundaries API BRA/ADM0 (miss → fetch, store)
    R->>N: GET gjDownloadURL (miss → stream, store)
    R-->>P: Region
    P->>K: load(Region)
    K->>N: GET HDX package_search groups:bra (miss → fetch, store)
    K->>N: GET kontur_population_BR_20261201.gpkg.gz (miss → stream .part, gunzip, rename)
    K->>K: read_info → memory estimate (fail early if > 8 GB)
    K->>K: pyogrio read with bbox, in chunks (h3, population, geom → center lon/lat)
    K-->>P: PopulationCells
    P->>G: parts.select → Selection
    P->>G: projection.choose, frame.fit → Frame
    P->>P: grid key → cache miss
    P->>K: footprints(kept cells), footprint case only
    P->>G: build_grid → DensityGrid
    P->>N: store grid .npz (atomic)
    P->>D: render(grid, style, text)
    D-->>P: Image
    P->>P: write PNG + sidecar (atomic)
    P-->>CLI: RenderResult
    CLI->>U: stdout: path, stderr: total population
```

### Warm-cache render (same region, new style)

```mermaid
sequenceDiagram
    participant U as User
    participant CLI as cli.py
    participant P as pipeline
    participant R as resolver
    participant C as cache
    participant D as render
    U->>CLI: popmap render --country BRA --style ember
    CLI->>P: render(RenderRequest)
    P->>R: resolve(RegionRequest)
    R->>C: geoBoundaries metadata + GeoJSON (hit, no network)
    R-->>P: Region
    P->>C: HDX metadata (hit) → release list for BR
    P->>P: grid key from Region identity, all_parts, releases, CRS, canvas, title band
    P->>C: grid .npz (hit)
    C-->>P: DensityGrid (no Kontur file read)
    P->>D: render(grid, ember, text)
    D-->>P: Image
    P->>P: write PNG + sidecar
    P-->>CLI: RenderResult
```

On a warm cache, the grid key is built without reading the Kontur file. The only inputs are the Region identity, the release dates from the cached HDX metadata, the projection (computed from the Region geometry alone), the canvas size, and whether a title band is reserved. The Part Rule needs populations, so it does not run on a cache hit. Its result is stored inside the cached grid.

Orientation and projection depend only on the kept Parts. To know the kept Parts, the Part Rule must run, which needs cells. On a cold cache this is fine. On a warm cache, the projection and orientation are read back from the grid header. So the grid key uses the **requested** orientation and size (`auto`, `portrait`, `landscape`, or explicit `W×H`) and the `--crs` value or `auto`. It does not use the values they resolve to. The resolved values are stored in the header.

## Components and Interfaces

### `cli.py`

The Typer app. It has three groups: `render`, `styles` (`list`, `show`, `delete`), and `cache` (`info`, `clear`). It parses options into a `RenderRequest`, calls `pipeline.render`, prints the output path on stdout, and maps `PopmapError` to one stderr line with exit code 1. Typer's own usage errors keep exit code 2. Each command's help text has an `Examples:` block taken from the command list in the prompt.

`render` options:

| Option | Meaning | Phase |
|---|---|---|
| `--country TEXT` | ISO2, ISO3, or English name | 1 |
| `--admin1 TEXT`, `--admin2 TEXT` | name or geoBoundaries `shapeID` | 2 |
| `--place TEXT`, `--place-result N` | Nominatim query and candidate number (1-based) | 2 |
| `--geojson PATH`, `--bbox W,S,E,N` | custom shapes | 2 |
| `--all-parts` | turn off the Part Rule | 1 |
| `--out, -o PATH` | output PNG | 1 |
| `--width N --height N`, `--orientation auto\|portrait\|landscape`, `--preview` | canvas | 1 |
| `--crs TEXT` | projection override | 1 |
| `--title TEXT` | name line text | 1 |
| `--style NAME\|PATH` | base style | 3 |
| `--background`, `--stops`, `--scale`, `--clip LO,HI`, `--gamma`, `--glow`, `--title-color`, `--lead-in-color`, `--credit-color` | style overrides | 3 |
| `--lead-in TEXT`, `--title-position top\|bottom`, `--no-title`, `--no-credit` | title and credit overrides, which are style fields | 3 |
| `--font PATH` | title font file (not a style field, because styles hold no paths) | 3 |
| `--save-style NAME` | save the Effective_Style | 3 |

### `pipeline.py`

```python
@dataclass(frozen=True)
class CanvasRequest:
    orientation: Literal["auto", "portrait", "landscape"] = "auto"
    width: int | None = None
    height: int | None = None
    preview: bool = False

@dataclass(frozen=True)
class RenderRequest:
    region: RegionRequest
    canvas: CanvasRequest
    crs: str | None
    style_ref: str                     # name or path; "mint" by default
    overrides: dict[str, object]       # dotted style field -> value, e.g. {"glow.strength": 0.3}
    title: str | None                  # --title
    font: Path | None
    out: Path | None
    save_style: str | None

@dataclass(frozen=True)
class RenderResult:
    png_path: Path
    sidecar_path: Path
    total_population: float

def render(req: RenderRequest, *, source: PopulationSource | None = None,
           cache: Cache | None = None) -> RenderResult: ...
def render_region(region: Region, req: RenderRequest, *, source: PopulationSource,
                  cache: Cache) -> RenderResult: ...   # used by the smoke test
```

Order inside `render`:

1. Validate the canvas options.
2. Resolve the style and apply overrides.
3. Check `--save-style` (it fails early if the name exists).
4. Resolve the region.
5. Build the grid key, then either load the grid from the cache or build it: load cells, check memory, select parts, choose the projection and frame, rasterize, and store.
6. Render.
7. Write the PNG and the sidecar.
8. Save the style.

### `regions/`

```python
@dataclass(frozen=True)
class RegionRequest:
    country: str | None = None
    admin1: str | None = None
    admin2: str | None = None
    place: str | None = None
    place_result: int = 1
    geojson: Path | None = None
    bbox: tuple[float, float, float, float] | None = None
    all_parts: bool = False

@dataclass(frozen=True)
class Region:
    name: str                          # display name; default title text
    kind: Literal["country", "admin1", "admin2", "place", "geojson", "bbox"]
    geometry: MultiPolygon             # EPSG:4326, split at ±180 per RFC 7946
    identity: str                      # stable key, see below
    countries: tuple[str, ...]         # ISO2 codes of Kontur files to load, sorted
    boundary_source: str               # e.g. "geoBoundaries gbOpen BRA ADM0 (IBGE)"
    boundary_license: str
    boundary_credit: str | None        # text for the image credit; None if not required
    show_default_title: bool           # False for --bbox without --title
    slug: str                          # for the default output name
```

`identity` values:

- `gb:{boundaryID}` for ADM0, or `gb:{boundaryID}:{shapeID}` for ADM1 and ADM2.
- `osm:{osm_type}/{osm_id}:{sha256(geometry)[:16]}` for places.
- `geojson:{sha256(file bytes)[:16]}` for GeoJSON files.
- `bbox:{w},{s},{e},{n}` for bounding boxes, with each number formatted with `repr(float)`.

**Resolver rules:**

- **Name matching:** normalize with `unicodedata.normalize("NFKD")`, drop combining marks, casefold, and collapse whitespace. Find the closest names with `difflib.get_close_matches(n=5, cutoff=0.6)`.
- **Country lookup** (`countries.py`): the bundled Natural Earth 1:50m admin-0 layer is stored as a GeoPackage with only these columns: `ADMIN`, `NAME`, `NAME_LONG`, `FORMAL_EN`, `NAME_EN`, `ISO_A2_EH`, `ISO_A3_EH`, `ADM0_A3`, and the geometry. The codes are always taken from the `_EH` fields, with `ADM0_A3` as a fallback, so `-99` values never surface.
- **Countries to load:**
  - `country`, `admin1`, `admin2`: the country's ISO2, plus any entry in `OVERSEAS[iso2]` whose bounding box intersects the region polygon. This is decided before the Part Rule runs, so the grid key can be built on a warm cache. A territory file is downloaded and then dropped when the Part Rule removes that territory. This is a known small cost.
  - `place`, `geojson`, `bbox`: every Natural Earth feature that intersects the region, plus the overseas entries that the region intersects.
- **The overseas table:** a dict `{parent_iso2: ((territory Country, (w, s, e, n)), …)}`: FR → GF, GP, MQ, RE, YT and US → PR, GU, VI, AS, MP, each confirmed on HDX in task 2.6. `kontur_codes()` in `countries.py` is the one place that turns a region into its list of Kontur files, for every region kind. A touched country with no ISO2 code (Somaliland, Northern Cyprus, Siachen Glacier) raises `PopulationDataMissingError`; a region that touches no country raises `EmptyRegionError`.
- **Admin areas:** `admin2` with `admin1` keeps the ADM2 features whose `shapely.point_on_surface` lies inside the ADM1 polygon. An exact `shapeID` match takes priority over a name match.
- **Places:** request `limit=10`, `accept-language=en`, and `polygon_geojson=1`. Keep only Polygon and MultiPolygon results. Take candidate `place_result` from that list.
- **Bounding boxes:** when `w > e`, the box becomes two polygons, `[w, 180]` and `[-180, e]`.
- **GeoJSON files:** read with `json` and `shapely.geometry.shape`, dissolve with `shapely.union_all`, and validate with `shapely.make_valid`.

**Rate limit for Nominatim:** the time of the last Nominatim request is kept in the cache folder in `nominatim.last`. Before a new request, popmap sleeps until at least one second has passed since then. Cached queries never reach this code.

### `population/`

```python
@dataclass(frozen=True)
class DatasetInfo:
    name: str             # "Kontur Population"
    iso2: str
    release: str          # "2026-12-01"
    license: str          # from HDX license_title
    url: str

@dataclass(frozen=True)
class PopulationCells:
    ids: np.ndarray                 # dtype S15: cell identifiers (H3 index strings for Kontur), sorted
    lon: np.ndarray                 # float64, cell centers in EPSG:4326
    lat: np.ndarray                 # float64
    population: np.ndarray          # float64, > 0
    mean_cell_area_km2: float       # true area; h3.cell_area for Kontur
    datasets: tuple[DatasetInfo, ...]

class PopulationSource(Protocol):
    def releases(self, countries: Sequence[str]) -> tuple[DatasetInfo, ...]:
        """Newest release per country. Network or cache only, no data read."""
    def estimate_rows(self, region: Region) -> int:
        """Upper bound on cells read, for the memory estimate."""
    def load(self, region: Region) -> PopulationCells:
        """Cells for the region, without outlines. Raises PopulationDataMissingError."""
    def footprints(self, cells: PopulationCells) -> tuple[np.ndarray, str]:
        """(shapely Polygons, their CRS), one per cell, in cells.ids order."""
```

The protocol fits a raster source such as WorldPop. Its cells are pixels, `ids` are `row,col` strings, and `footprints()` returns pixel squares in the raster's CRS. The Gridder only uses `lon`, `lat`, `population`, `mean_cell_area_km2`, and, in the footprint case, the outlines from `footprints()`. It never needs to know about H3.

`KonturSource.load`:

1. Call `releases(region.countries)`. For each ISO2 this runs `package_search` with `fq=organization:kontur AND groups:{iso3.lower()}` and `rows=50`, reading the response from the cache. It keeps resources whose `name` matches `^kontur_population_{ISO2}_(\d{8})\.gpkg(\.gz)?$` and picks the largest date. If none match, it raises `PopulationDataMissingError(country, iso2)`.
2. Fetch each file. The cache path is `kontur/{ISO2}_{YYYYMMDD}.gpkg`. Downloads are decompressed as a stream on the way in.
3. Read the file in chunks of at most 500,000 rows with pyogrio (for example `pyogrio.open_arrow` with `batch_size`, or `skip_features` and `max_features`). Read `h3`, `population`, and the geometry. A `country` region reads the whole file with no bbox filter, because the geoBoundaries outline can be coarse and miss populated islands (Fiji's Ono-i-Lau, France's Ouessant). Every other kind passes `bbox=` in the file's CRS: the region's bounds padded by 0.05°. A region that crosses the antimeridian is read as two bounding boxes. popmap checks that the CRS is EPSG:3857. For each chunk, take the centroid of each outline, convert it to EPSG:4326 longitude and latitude, convert the IDs to `S15`, and drop the geometry before the next chunk is read.
4. Unless the region kind is `country`, keep the cells whose center lies inside `region.geometry`, using `shapely.contains_xy` on `lon` and `lat`.
5. Combine the countries. Sort all rows by `h3` (stable) and add the populations of rows that share an `h3` with `np.add.reduceat`. A hexagon that crosses a border appears in each country's file with only that country's share of its people; the sums match Kontur's global file exactly (see the live checks).
6. Compute `mean_cell_area_km2` as the mean of `h3.cell_area(c, unit="km^2")` over every k-th cell, where `k = max(1, n // 10_000)`. Add the comment `# ponytail: sampled mean of ≤10k cells; enough for the case threshold, swap for a full pass if the threshold ever needs to be exact.`

`KonturSource.footprints(cells)` reads the same files again in the same chunked way, keeps the rows whose ID is in `cells.ids` (`np.searchsorted` on the sorted IDs), and returns their outlines in `cells.ids` order, in EPSG:3857. The pipeline calls it only in the footprint case. That case happens for regions up to roughly 2,500 km across at the default size, such as metropolitan France or a US state, so it loads outlines for at most about a million cells.

### `geo/parts.py`: the Part Rule

```python
@dataclass(frozen=True)
class DroppedCluster:
    centroid_lonlat: tuple[float, float]
    population: float
    part_count: int

@dataclass(frozen=True)
class Selection:
    geometry: MultiPolygon           # kept Parts, EPSG:4326
    cells: PopulationCells           # kept cells
    dropped: tuple[DroppedCluster, ...]
    dropped_population: float

def select(region: Region, cells: PopulationCells, *, all_parts: bool) -> Selection: ...
```

The rule applies only when `region.kind` is `country`, `admin1`, `admin2`, or `place` and `all_parts` is false.

1. Take the Parts with `shapely.get_parts(region.geometry)`. Project them to Lambert azimuthal equal-area centered on the centroid of the largest Part. Distances are then in metres and continuous across the antimeridian.
2. Build an `STRtree` of the Parts. `tree.query(parts, predicate="dwithin", distance=300_000)` returns pairs of Parts. Turn the pairs into a sparse matrix and get the Clusters with `scipy.sparse.csgraph.connected_components`.
3. Find each cell's nearest Part, with `lon` and `lat` projected the same way, in two steps:
   - For each Part, take the cells inside the Part's bounding box with numpy, then test them with `shapely.contains_xy` on the Part. Each cell inside a Part gets that Part, at distance 0. No Point objects are made for these cells.
   - Only the remaining cells, mostly coastal hexagons just outside a coarse outline, become Points and go through `tree.query_nearest(points, return_distance=True, all_matches=False)` on the tree of Parts.

   The result is the same as calling `query_nearest` on every cell, but much faster. Each nearest-Part lookup measures the distance to a detailed outline. Doing that for all of Brazil's 2.26 million cells took 162 s. The two-step version took 1.7 s for Brazil and 2.9 s for the United States (4.2 million cells) in Phase 1.
4. Each Cluster's population is `np.bincount(cluster_of_nearest_part, weights=population)`. A Cluster is kept when its population is at least 10% of the total.
5. A cell is kept when its nearest Part is in a kept Cluster and is less than 300 km away. Every other cell is counted as dropped.

### `geo/projection.py`

```python
def lon_span_and_center(geom: MultiPolygon) -> tuple[float, float, float]:
    """(span_deg, center_lon, center_lat).

    If the Parts' bounds reach both -180 and 180, negative longitudes are
    shifted by +360 before the bounding box is taken.
    """

def choose_crs(geom: MultiPolygon, override: str | None) -> pyproj.CRS:
    """With an override: pyproj.CRS.from_user_input, raising InvalidCRSError on failure.
    Span < 6°: UTM zone floor((lon + 180) / 6) + 1, EPSG 326xx north or 327xx south.
    Otherwise: +proj=laea +lat_0=<center_lat> +lon_0=<center_lon> +datum=WGS84 +units=m.
    """
```

### Framing (`geo/rasterize.py`)

```python
@dataclass(frozen=True)
class Frame:
    crs: pyproj.CRS
    canvas: tuple[int, int]          # (W, H)
    orientation: Literal["portrait", "landscape", "custom"]
    title_band: bool
    grid_shape: tuple[int, int]      # (rows, cols) = (H - band, W)
    transform: Affine                # map frame pixel -> projected metres
    pixel_size_m: float
```

- **Canvas size:**
  - Explicit `W×H` when both `--width` and `--height` are given.
  - With `portrait` or `landscape`, the fixed size for that orientation.
  - With `auto`, project the kept geometry and compare its bounds: if `bw > 1.2 * bh`, use 4500 × 3600, otherwise 3600 × 4500.
  - With `--preview`, divide each edge by 4 using integer division.
- **Layout:**
  - `margin = round(0.05 * short_edge)`.
  - `band = round(0.10 * H)` when the title is shown, otherwise 0.
  - The map frame (the grid) is `W` by `rows`, with `rows = H - band + margin` when there is a band and `rows = H` when there is not.
  - The map area is the frame minus `margin` on every side: `W - 2·margin` by `rows - 2·margin`. With a band, that is `H - band - margin` tall, so there is no margin between the band and the map.
  - `pixel_size = max(bw / map_w, bh / map_h)`.
  - The bounds are centered in the map area, and the map area is centered in the map frame.
  - The renderer pastes the frame at `y = band - margin` for a top title and at `y = 0` for a bottom title. The frame's first or last `margin` rows then overlap the inner edge of the band. Those rows are inside the frame's margin, so they hold only background and hexagons that lie just beyond the boundary. The title is drawn after the paste, centered in the full band.
- **North up:** the transform has no rotation.

### `geo/rasterize.py`: the density grid

```python
@dataclass(frozen=True)
class DensityGrid:
    density: np.ndarray              # float32 (rows, cols), people/km², exactly 0 = unpopulated
    crs_wkt: str
    transform: tuple[float, float, float, float, float, float]
    pixel_size_m: float
    canvas: tuple[int, int]
    orientation: str
    title_band: bool
    method: Literal["footprint", "aggregate"]
    hexagon_width_px: float
    total_population: float          # population drawn
    dropped: tuple[DroppedCluster, ...]
    outside_frame_population: float
    datasets: tuple[DatasetInfo, ...]
```

**Pixel ground area.** For each pixel center, transform it back to longitude and latitude. Get `areal_scale` from `pyproj.Proj(crs).get_factors(lon, lat)`. The ground area in km² is `pixel_size_m² / areal_scale / 1e6`. This is computed only for pixels that hold population.

**Choosing the case.** Let `A_px` be the ground area of the pixel at the center of the map area.

- If `A_px < mean_cell_area_km2`, use the **footprint** case.
- Otherwise use the **aggregate** case.

This is `rasterize.uses_footprints(frame, mean_cell_area_km2) -> bool`. The pipeline calls it before `build_grid`, so it can fetch outlines only when they are needed.

**Hexagon width in pixels.** For a regular hexagon of area `A`, the width across flat sides is `sqrt(2A/√3)`. So `hexagon_width_px = sqrt(2·mean_cell_area_km2/√3)·1000 / pixel_size_m`. popmap warns when this is 8 or more.

**Aggregate case:**

```text
col, row = ~transform * project(lon, lat)
inside   = 0 <= col < cols and 0 <= row < rows
flat     = row * cols + col
pop_px   = np.bincount(flat[inside], weights=population[inside], minlength=rows*cols)
density  = pop_px / ground_area(pixels where pop_px > 0)
```

**Footprint case:**

```text
labels  = rasterio.features.rasterize(zip(footprints_in_crs, 1..n), out_shape, transform,
                                      fill=0, all_touched=False, dtype=int32)
count_i = np.bincount(labels.ravel(), minlength=n+1)        # pixels covered per cell
area_i  = np.bincount(labels.ravel(), weights=ground_area.ravel(), minlength=n+1)
for cells with count_i == 0: fall back to adding the population to the pixel that contains the center (aggregate rule)
density[labels == i] = population_i / area_i
```

The outlines come from `source.footprints(selection.cells)` and are passed to `build_grid`. They are reprojected from their CRS with pyproj through `shapely.transform`. They are processed in sorted `ids` order, so overlapping edge pixels always go to the same cell. Add the comment `# ponytail: rasterio iterates shapes in Python (~10 µs each); fine to a few million cells; upgrade path is GDAL rasterize straight from the GeoPackage.`

**Conservation.** In both cases, the sum of `density × ground_area` equals the population of every cell whose center lies inside the frame. Cells whose center is outside the frame are summed into `outside_frame_population` and reported with a warning.

**Memory estimate.** `rasterize.check_memory` runs twice. Each time, if `peak_bytes` is above 8 GB, popmap raises `MemoryBudgetError(estimate_gb)`.

1. Before any rows are read, the pipeline checks the cost of loading the cells and building the grid:

   ```text
   peak_bytes = rows × BYTES_PER_ROW + W × H × BYTES_PER_PIXEL
   ```

   `rows` comes from `source.estimate_rows`, which uses the `pyogrio.read_info(path)["features"]` count of each file. This is exact for a country, which reads its whole files, and an upper bound for other regions, because their bbox filter is ignored.

2. In the footprint case only, after the Part Rule and before the outlines are read, the pipeline checks the cost of the outlines and the rasterizing:

   ```text
   peak_bytes = kept rows × FOOTPRINT_BYTES_PER_ROW
   ```

   This peak does not depend on the canvas size.

The footprint case costs about 7 times more per row than the aggregate case, but it only happens for regions up to roughly 2,500 km across. One combined constant would have to use the footprint cost for every render and would refuse the United States and India. That is why there are two checks.

The constants live in `settings.py`, with the measurements in a comment. Each is the measured cost plus 25%. Task 1.17 measured them: 483 bytes per row (Brazil) and 53 bytes per pixel (USA) in the aggregate case, and 3,591 bytes per kept row (France) in the footprint case.

### `render/`

All of these are small pure functions:

```python
# scale.py
def scale(density: np.ndarray, kind: Literal["log", "quantile", "linear"],
          clip: tuple[float, float], gamma: float) -> np.ndarray:
    """float32 t in [0, 1] for populated pixels, NaN elsewhere."""
```

- **log:** `lo, hi = np.percentile(log10(d_pop), clip)`, then `t = clip01((log10 d - lo) / (hi - lo))`.
- **linear:** the same formula without `log10`.
- **quantile:** `s = np.sort(d_pop)`. Then `t = ((searchsorted(s, d, "left") + searchsorted(s, d, "right") - 1) / 2) / (n - 1)`. This is the mid-rank, so equal densities get the same `t`.
- **Degenerate input:** if `hi <= lo` or `n == 1`, then `t = 1`.
- **Gamma:** afterwards, `t = t ** gamma`.

```python
# colormap.py
def build_lut(stops: Sequence[str], size: int = 4096) -> np.ndarray:  # (size, 3) uint8
def hex_to_rgb(color: str) -> tuple[int, int, int]
def srgb_to_oklab(rgb: np.ndarray) -> np.ndarray
def oklab_to_srgb(lab: np.ndarray) -> np.ndarray
```

The OKLab conversion uses Björn Ottosson's published matrices. The stops are converted to OKLab, interpolated piecewise linearly with evenly spaced positions, converted back to sRGB, clipped, and rounded.

```python
# compose.py
def colorize(t: np.ndarray, populated: np.ndarray, lut: np.ndarray, background: str) -> np.ndarray
def render(grid: DensityGrid, style: Style, text: TitleText, font: Path | None) -> Image.Image
```

`render` does the following:

1. Fill a canvas of size `W×H` with the background color.
2. Color the map frame with `colorize`. Populated pixels get `lut[round(t * 4095)]`, and all other pixels get the background color.
3. Apply glow.
4. Paste the map frame at y = `band` (title at top) or y = 0 (title at bottom).
5. Draw the title block and the credit line.

```python
# effects.py
def glow(rgb: np.ndarray, t: np.ndarray, strength: float, radius: float, threshold: float) -> np.ndarray
```

With strength 0, `glow` returns the input unchanged. Otherwise:

```text
src = rgb/255 * (t > threshold)
b   = gaussian_filter(src, sigma=(radius*long_edge, radius*long_edge, 0))
out = 1 - (1 - rgb/255) * (1 - strength*b)
```

The result is rounded to `uint8`.

```python
# typography.py
@dataclass(frozen=True)
class TitleText:
    name: str | None          # already upper-cased; None = no title
    credit: str

def draw_title(img, band_box, name, lead_in, style, font_path) -> None
def draw_credit(img, text, color, short_edge, margin, font_path) -> None
def tracked_width(font, text, tracking_px) -> float
```

**Sizes** are fractions of the short edge. They are a starting point, to be tuned by eye against the references:

- Name: 0.045
- Lead-in: 0.018
- Credit: 0.009
- Gap between the two title lines: 0.012

**Placement:**

- The title block is centered vertically in the band.
- The name is drawn one glyph at a time. Each step advances by `font.getlength(ch) + tracking·size`.
- If the name is wider than `W - 2·margin`, the size becomes `size·available/width`, rounded down to an integer. popmap re-measures and repeats until the name fits.
- The credit's baseline sits at `H - margin/2`.

**Font:** Bodoni Moda Medium (static TTF, SIL OFL 1.1). It is bundled at `assets/fonts/BodoniModa-Medium.ttf` with `OFL.txt`.

### `styles/`

`model.py`. The field order matches the table in `visual-style.md`:

```python
HEX = r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$"
Color = Annotated[str, StringConstraints(pattern=HEX)]

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

class Glow(_Strict):
    strength: float = Field(0.0, ge=0, le=1, description="0 disables glow.")
    radius: float = Field(0.004, gt=0, le=0.1, description="Fraction of the image's long edge.")
    threshold: float = Field(0.6, ge=0, le=1, description="Only t above this glows.")

class Title(_Strict):
    show: bool = True
    position: Literal["top", "bottom"] = "top"
    lead_in: str = "Population Density of"
    color: Color = "#262B36"
    lead_in_color: Color = "#8A8D93"
    tracking: float = Field(0.25, ge=0, le=2, description="Letter-spacing in em.")

class Credit(_Strict):
    show: bool = True
    color: Color = "#9A9C9F"

class Style(_Strict):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]+$", max_length=64)
    description: str = ""
    background: Color = "#F1F1EE"
    stops: tuple[Color, ...] = Field(MINT_STOPS, min_length=2, max_length=9)
    scale: Literal["log", "quantile", "linear"] = "log"
    clip_percentiles: tuple[float, float] = (1.0, 99.8)   # validator: 0 <= lo < hi <= 100
    gamma: float = Field(1.0, gt=0)
    glow: Glow = Glow()
    title: Title = Title()
    credit: Credit = Credit()

    def to_json(self) -> str: return self.model_dump_json(indent=2) + "\n"
    @classmethod
    def from_json(cls, text: str) -> "Style": return cls.model_validate_json(text)
```

`visual-style.md` gives no ranges for `glow.radius` and `title.tracking`. The bounds above (radius from 0 to 0.1, tracking from 0 to 2) are mine. Using tuples keeps the model hashable and frozen. A JSON array loads back into the same tuple, so a saved style round-trips exactly.

`store.py`:

```python
def resolve(ref: str) -> Style
    # path if ref ends in ".json" or contains os.sep or "/"; else user dir, then presets
def apply_overrides(base: Style, overrides: Mapping[str, object]) -> Style
    # deep-merge dotted keys into base.model_dump(), then Style.model_validate
def save(style: Style, name: str) -> Path      # StyleExistsError if a user file exists; atomic write
def list_styles() -> list[StyleEntry]          # name, description, origin: builtin | user | user-overrides-builtin
def show(name: str) -> str                     # Style.to_json()
def delete(name: str) -> None                  # user only; BuiltInStyleError, StyleNotFoundError
```

The **Effective_Style** is built in this order:

1. Resolve the base: a file path, then a user style, then a built-in.
2. Merge in the command-line overrides.
3. Run one pydantic validation on the merged result.

`ValidationError` is turned into `StyleValidationError`. Its message is `"<field.path>: <msg>"`, using the first error and `".".join(loc)`.

**Command-line overrides map to style fields as follows:**

| Option | Style field |
|---|---|
| `--background` | `background` |
| `--stops` | `stops` (comma-split) |
| `--scale` | `scale` |
| `--clip` | `clip_percentiles` |
| `--gamma` | `gamma` |
| `--glow` | `glow.strength` |
| `--title-color` | `title.color` |
| `--lead-in-color` | `title.lead_in_color` |
| `--credit-color` | `credit.color` |
| `--lead-in` | `title.lead_in` |
| `--title-position` | `title.position` |
| `--no-title` | `title.show=false` |
| `--no-credit` | `credit.show=false` |

`--title` and `--font` are not style fields.

### `net.py` and `cache.py`

```python
class Cache:
    def __init__(self, root: Path): ...
    def path(self, kind: str, key: str) -> Path         # kind in {"api", "boundaries", "places", "kontur", "grids"}
    def get(self, kind: str, key: str) -> Path | None
    def put_bytes(self, kind: str, key: str, data: bytes) -> Path      # tmp + os.replace
    def put_stream(self, kind: str, key: str) -> ContextManager[BinaryIO]   # tmp, rename on clean exit
    def info(self) -> dict[str, int]                    # bytes per kind
    def clear(self) -> int                              # bytes freed

def get_json(url: str, params: dict, *, kind: str, key: str) -> Any
def download(url: str, *, kind: str, key: str, gunzip: bool = False) -> Path
```

- **Client:** one `httpx.Client` with `User-Agent: popmap/{version} (+https://github.com/<owner>/popmap)`, a timeout of 30 s connect and 120 s read, and `follow_redirects=True`.
- **Retries:** up to 3, for `httpx.TransportError`, `httpx.TimeoutException`, 429, and 5xx. The waits are 1 s, 2 s, and 4 s, or the `Retry-After` value when the server sends one.
- **Progress:** logged to stderr every 5% of `Content-Length`.
- **Decompression:** `gunzip=True` streams the body through `gzip.GzipFile` into the temporary file. Only the `.gpkg` is kept.
- **Temporary files:** `<final>.part`. Leftover `.part` files are deleted at startup.
- **Cache keys:** each key is a string and becomes the file path under `<cache>/<kind>/`. API keys are a `sha256` of the URL and its sorted query parameters.

### `settings.py`

- Cache root: `platformdirs.user_cache_dir("popmap")`.
- Style folder: `platformdirs.user_config_dir("popmap")/styles`.
- Also holds the constants: canvas sizes, margin and band fractions, Part Rule values, memory budget, and `GRID_FORMAT_VERSION = 1`.

## Data Models

### Grid cache

- **Key:** the first 32 hex characters of the `sha256` of this JSON, serialized with `sort_keys=True`:

  ```json
  {"v": GRID_FORMAT_VERSION, "region": Region.identity, "all_parts": bool,
   "datasets": [["BR", "20261201"], ...], "crs": "--crs value or 'auto'",
   "canvas": "auto|portrait|landscape|WxH", "preview": bool, "title_band": bool}
  ```

- **Stored at:** `<cache>/grids/<key>.npz`. The file holds a `density` array (float32) and a `header` array, which is a JSON string containing every other `DensityGrid` field.
- **Written with:** `np.savez_compressed` into a temporary file, then `os.replace`.
- **Staleness:** every input that changes the grid is part of the key. A changed input gives a new key, so popmap never needs to check whether a cached grid is out of date. A change in gridding code bumps `GRID_FORMAT_VERSION`. A file that fails to load (`zipfile.BadZipFile`, `KeyError`, `ValueError`) is deleted and rebuilt with a warning.
- **New releases:** a new Kontur release is noticed only after the HDX metadata cache is cleared, because a repeated command makes no network requests (Requirement 4.3).

### Sidecar and PNG metadata

The same JSON is written to `<out>.json` and to one PNG `iTXt` chunk with the key `popmap`:

```json
{
  "popmap_version": "0.1.0",
  "region": {"name": "Brazil", "kind": "country", "identity": "gb:BRA-ADM0-88855331",
             "boundary_source": "...", "boundary_license": "CC BY 3.0 IGO"},
  "population": [{"name": "Kontur Population", "iso2": "BR", "release": "2026-12-01",
                  "license": "Creative Commons Attribution International (CC BY)",
                  "note": "Modeled grid derived from census, settlement and building data; not raw census counts."}],
  "attribution": "Data: Kontur Population (CC BY) · Boundary: geoBoundaries (CC BY 3.0 IGO)",
  "projection": "<EPSG code, or WKT2 when there is none>", "pixel_size_m": 1421.7, "method": "aggregate",
  "canvas": [3600, 4500], "orientation": "portrait",
  "total_population": 203062512, "dropped_parts": [...], "outside_frame_population": 0,
  "style": { ...Effective_Style... }
}
```

The image file contains no timestamps or absolute paths. The PNG is written with `PIL.Image.save(format="PNG", pnginfo=..., compress_level=6)` and nothing else, which makes the output byte-identical for identical input.

### Default output name

`<slug>-<style.name>[-preview].png` in the current folder.

- `slug` is NFKD-normalized, accents removed, lowercased, and each run of non-alphanumeric characters is replaced by `-`.
- For `admin2` it is `<admin1 slug>-<admin2 slug>` when `--admin1` was given.
- For `bbox` it is the `--title` slug, or `bbox` when no title is given.

## Error Handling

Every user-facing error is a subclass of `PopmapError(message, hint)`. The CLI prints `Error: {message} {hint}` on one stderr line and exits with code 1. Unexpected exceptions keep their traceback, because those are bugs.

| Error | Raised when | Message (hint) |
|---|---|---|
| `RegionOptionError` | no region option, several region options, `--admin*` without `--country`, only one of `--width`/`--height` | "Choose exactly one region: --country, --place, --geojson or --bbox." / "--admin1 needs --country." / "--width and --height must be given together." |
| `UnknownCountryError` | no country match | "Unknown country 'Brasl'. (Did you mean: Brazil, …?)" |
| `UnknownAdminAreaError` | no admin match | "No ADM1 area named 'Alabam' in United States of America. (Closest: Alabama, …)" |
| `AmbiguousAdminAreaError` | several matches; up to 10 are listed, in file order | "'Washington' matches 31 ADM2 areas: Washington (shapeID …, in Utah), … and 21 more. (Add --admin1 or pass a shapeID.)" |
| `AdminLevelMissingError` | geoBoundaries returns 404 | "geoBoundaries has no ADM2 boundaries for Liechtenstein." |
| `PlaceNotFoundError` | no polygon result | "No outline found for 'Springfield'. (Try a more specific name, --bbox, or --geojson.)" |
| `PlaceResultOutOfRangeError` | `--place-result` too large | "--place-result 7, but only 3 candidates have outlines." |
| `InvalidGeoJSONError` | unreadable file, not GeoJSON, points or lines only, coordinates out of range | "bay-area.geojson contains no polygons; only Polygon or MultiPolygon can define a region." / "…coordinates are outside longitude/latitude range; GeoJSON must be EPSG:4326." |
| `InvalidBBoxError` | wrong count or range | "--bbox must be WEST,SOUTH,EAST,NORTH in degrees, e.g. -74.3,40.4,-73.6,41.0." / "SOUTH (41.0) must be less than NORTH (40.4)." |
| `PopulationDataMissingError` | no Kontur resource | "No Kontur Population file for Western Sahara (EH). (Change the shape so it does not cover that country.)" |
| `DownloadError` | retries exhausted, or not cached while offline | "Could not download from data.humdata.org after 3 attempts. (Check your internet connection; cached data is used when available.)" |
| `EmptyRegionError` | zero populated cells after selection | "No populated hexagons in 'New York'. Nothing to draw." |
| `InvalidCRSError` | pyproj rejects `--crs` | "Unknown CRS 'EPSG:99999'." |
| `MemoryBudgetError` | estimate > 8 GB | "This render needs about 11.2 GB of memory, above the 8 GB limit. (Use --preview or a smaller --width/--height.)" |
| `StyleNotFoundError` | unknown name or path | "No style named 'neno'. (Available: dusk, ember, ink, mint, neon, ocean.)" |
| `StyleValidationError` | pydantic rejects the style or an override | "Style 'neon': stops.2: '#GG0000' is not a #RGB or #RRGGBB color." / "glow.strength: must be at most 1." |
| `StyleFileError` | style file missing or not JSON | "Cannot read style file ./my-styles/neon-v2.json: not valid JSON (line 4)." |
| `StyleExistsError` | `--save-style` name taken | "A user style named 'neon' already exists. (Run `popmap styles delete neon` or pick another name.)" |
| `BuiltInStyleError` | deleting a built-in | "'mint' is a built-in style and cannot be deleted." |
| `FontError` | `--font` unreadable | "Cannot load font file ./fonts/x.ttf." |

These are warnings, not errors. They go to stderr and the render continues:

- Hexagons will be clearly visible.
- Clusters were dropped (with their location and population).
- Population fell outside the frame.
- A cached grid was corrupt and is being rebuilt.

## Correctness Properties

These are plain statements that guide the implementation. They are not property-based tests (`tech.md` rules those out). The ones marked **tested** have an example-based test in the suite. The others are checked by eye or by running the commands at each checkpoint.

### Property 1: Population is conserved

For any selected cells and frame, the sum over the Density_Grid of `density × ground area` equals the population of the cells whose centers lie inside the frame, within 0.5%. This holds for both the footprint and the aggregate case. Tested in both cases.

**Validates: Requirements 10.2, 10.3, 10.4**

### Property 2: Empty means zero

For any grid, a pixel that no kept cell contributes to has density exactly 0. Tested.

**Validates: Requirements 10.5**

### Property 3: Background if and only if zero

For any grid and style with glow off, a pixel of the map frame has the background color exactly when its density is 0. Tested.

**Validates: Requirements 11.6, 11.7**

### Property 4: Scales are monotonic

For every scale type, clip values, and gamma, `d1 < d2` implies `t(d1) ≤ t(d2)`. Tested for log, quantile, and linear.

**Validates: Requirements 11.8, 28.4**

### Property 5: Rendering is deterministic

For any grid, style, and text, rendering twice produces byte-identical PNG bytes. Tested.

**Validates: Requirements 14.7, 14.8**

### Property 6: Styles round-trip

For any valid style `s`, `Style.from_json(s.to_json()) == s`. Tested on every preset and one custom style.

**Validates: Requirements 22.8**

### Property 7: Validation is strict

For any style with a bad color, an unknown field, or fewer than 2 stops, loading it raises a validation error. Tested.

**Validates: Requirements 22.3, 22.4, 22.5**

### Property 8: No smoothing reaches the data

For any render, the Density_Grid is produced only by `bincount` and label rasterization. Glow works on the colored image, never on `density`. Checked by code review.

**Validates: Requirements 10.6, 29.3**

### Property 9: Aspect ratio is preserved

For any frame, one `pixel_size` is used for both axes. Checked by eye.

**Validates: Requirements 9.10**

### Property 10: The Part Rule keeps the main parts

For the regions used at the checkpoints, USA keeps the lower 48, Malaysia keeps both halves, and Brazil drops Trindade. Checked at the Phase 1 and Phase 2 checkpoints.

**Validates: Requirements 7.1, 7.2, 7.3**

## Testing Strategy

The suite follows `tech.md`: pytest only, no network, no mocking libraries, no property-based tests, and well under a minute in total. The main check is looking at the rendered maps at each checkpoint.

The fixtures in `tests/conftest.py` are built in code:

- `cells`: about 40 real H3 resolution 8 cells around one point (`h3.grid_disk`, k=3) with known populations, plus 3 isolated cells. `FakeSource.footprints` returns outlines from `h3.cell_to_boundary`, converted to EPSG:3857.
- `region`: a square polygon around those cells, with kind `geojson`, so the Part Rule is skipped.
- `FakeSource`: a `PopulationSource` that returns `cells`.
- `laea_frame(pixel_size)`: a frame in an equal-area projection, so each pixel's ground area is exactly `pixel_size²`.

| File | Test | Property |
|---|---|---|
| `test_grid.py` | `test_conservation_aggregate`: pixel size 3 km | 1 |
| `test_grid.py` | `test_conservation_footprint`: pixel size 100 m, including one cell that covers no pixel | 1 |
| `test_grid.py` | `test_unpopulated_pixels_are_zero` | 2 |
| `test_render.py` | `test_background_iff_zero`: glow off | 3 |
| `test_render.py` | `test_scale_monotonic[log, quantile, linear]` | 4 |
| `test_render.py` | `test_render_deterministic`: two PNG byte strings compared | 5 |
| `test_styles.py` | `test_presets_load` | 6 |
| `test_styles.py` | `test_round_trip` | 6 |
| `test_styles.py` | `test_rejects_bad_color`, `test_rejects_unknown_field`, `test_rejects_too_few_stops` | 7 |
| `test_smoke.py` | `test_end_to_end`: `pipeline.render_region(region, req, source=FakeSource(), cache=Cache(tmp_path))` writes a PNG of the requested size, and the sidecar's `total_population` equals the fixture total | — |

That is 12 test functions, or 14 cases once the parametrized test is counted. Nothing else gets an automated test. Parsing, error wording, logging, and data classes are covered by running the commands.

Manual checks happen at the checkpoints listed in the task plan: a side-by-side look at the reference images, a check of the warm-cache network behavior, and timing a restyle.

---
inclusion: always
---

# Data sources

This file records what is known about each external data source. HDX, geoBoundaries, and Nominatim were checked with live requests in December 2026 (see the "Live service checks" table in the design). The facts marked **Confirmed** come from those checks. **If you add a client for a new service, make one real request first and confirm the response shape. If something here is wrong, fix this file and say so.**

## Population: Kontur Population (the only source in phases 1 to 3)

**What it is.** A global grid of H3 hexagons at resolution 8 (average area about 0.74 km², marketed as "400m"), each with an estimated resident population. It is modeled: Kontur combines the Global Human Settlement Layer, Meta's High Resolution Settlement Layer, building footprints, and land cover, then scales totals to official population figures. Water, forest, ice, and similar land are marked unpopulated.

**Where it is.** The Humanitarian Data Exchange (HDX), under the organization `kontur`.

- Global file: dataset `kontur-population-dataset`. It is several gigabytes. Do not use it.
- Per-country files: one HDX dataset per country, titled "<Country>: Population Density for 400m H3 Hexagons", for example `https://data.humdata.org/dataset/kontur-population-kenya`. Use these.
- Overseas territories have their own files. **Confirmed** with `groups:{iso3}` for French Guiana (GUF), Guadeloupe (GLP), Martinique (MTQ), Réunion (REU), Mayotte (MYT), Puerto Rico (PRI), Guam (GUM), US Virgin Islands (VIR), American Samoa (ASM), and the Northern Mariana Islands (MNP). Each has `kontur_population_{ISO2}_20261201.gpkg`. They are listed in the `OVERSEAS` table in `regions/countries.py`.
- **Confirmed:** Kosovo's HDX group is `xkx` (`groups:kos` returns nothing) and its file is `kontur_population_XK_…`.
- **Confirmed:** a hexagon that crosses a national border appears in each neighbor's file, holding only that country's share of its people. The shares add up to Kontur's global total exactly (checked against the global resolution-4 file around Basel, Strasbourg, and Konstanz). When combining files, add the rows that share an H3 index; do not keep just one.

**File format.** GeoPackage, gzip-compressed. A dataset can list several releases. **Confirmed:** the newest release is dated 2026-12-01, and the US dataset lists three releases, and its file is 294,684,955 bytes compressed.

- The resource `name` has no `.gz`, for example `kontur_population_BR_20261201.gpkg`.
- The resource `url` ends in `.gpkg.gz`.
- The dataset license is `cc-by`, titled "Creative Commons Attribution International (CC BY)".

| Column | Type | Meaning |
|---|---|---|
| `h3` | text | H3 cell index, resolution 8 |
| `population` | double | people in the hexagon |
| `geom` | polygon | hexagon outline in **EPSG:3857** |

Only populated hexagons are present. A missing hexagon means zero.

**How to fetch.**

1. Use the HDX CKAN API (`https://data.humdata.org/api/3/action/package_search`) to find the country's datasets within the `kontur` organization. **Confirmed:** filter with `fq=organization:kontur AND groups:{iso3 lowercase}`, for example `groups:bra`. Searching on `res_name` does not work.
2. Do not guess the dataset slug from the country name. Match on the resource `name` with `^kontur_population_{ISO2}_(\d{8})\.gpkg(\.gz)?$`. Matching on `_BR_` alone is not enough, because the same search also returns `kontur_boundaries_BR_…`.
3. Choose the resource with the latest date in its name. Record that date; it is part of the cache key and the output metadata.
4. Download from the resource `url`, decompress, cache.

**How to read.**

- For every region except a whole country, reproject the region's bounding box to EPSG:3857 and pass it as a `bbox` filter when reading. A whole country reads its files with no filter, since a coarse outline's box can miss populated islands.
- For a whole country (`--country` alone), keep every hexagon in the country's file. Do not clip against the geoBoundaries outline, which can be coarse (France has one vertex every 2 km) and would drop dense coastal hexagons. For every other region, clip against the region polygon as below.
- A hexagon belongs to the region if its center point is inside the region polygon. Do not cut hexagons; that would require splitting population counts, which the data does not support.
- Take hexagon area from the H3 index (`h3.cell_area(cell, unit="km^2")`), never from the Web Mercator geometry. See the area rule in `tech.md` for how density is computed.

**License.** Creative Commons Attribution International (CC BY). Attribution is required: see the last section.

## Boundaries: geoBoundaries (countries, states, counties)

**What it is.** Open administrative boundaries for every country at levels ADM0 (country), ADM1 (state or province), ADM2 (county or district), and sometimes deeper.

**API.** `https://www.geoboundaries.org/api/current/gbOpen/{ISO3}/{ADM_LEVEL}/` returns JSON metadata.

- **Confirmed** metadata fields include `boundaryID`, `boundaryName`, `boundaryLicense`, `boundarySource`, `gjDownloadURL`, and `simplifiedGeometryGeoJSON`.
- **Confirmed:** a level that does not exist returns HTTP 404 (for example `LIE/ADM3`).
- **Confirmed:** the GeoJSON file is a FeatureCollection with a `crs` member of `urn:ogc:def:crs:OGC:1.3:CRS84`, which pyogrio reports as EPSG:4326. It is served as `application/octet-stream`. Geometries are Polygon or MultiPolygon.
- **Confirmed** feature properties, all strings: `shapeName` (for example "Alabama"), `shapeISO`, `shapeID`, `shapeGroup`, `shapeType`.
- Licenses vary per boundary. Examples: Brazil CC BY 3.0 IGO, France CC0, USA "Public Domain", Kosovo CC BY-SA 2.0.
- France's ADM0 is metropolitan France only, with a coarse outline (3,492 vertices).
- The USA ADM0 outline includes the overseas territories. It reaches from -179.1° to 179.8° longitude, because the Aleutians are already split at ±180.
- Kosovo is `XKX` in geoBoundaries and HDX but `KOS` in Natural Earth. `regions/countries.py` maps one to the other.

**Use.**

- Country: fetch ADM0 for the ISO3 code.
- State or county: fetch the ADM1 or ADM2 file for the country, then select the feature by `shapeName`.
- Match names case-insensitively and ignoring accents. On no match, show the closest names. On several matches (many countries reuse district names), list them and ask the user to be more specific.
- Not every country has ADM2. A 404 means the level is missing. Report that plainly.

**License.** The `gbOpen` release is openly licensed, with the exact license given per boundary in the API metadata. Record it.

## Named places: OpenStreetMap Nominatim (cities and anything else by name)

**API.** `https://nominatim.openstreetmap.org/search` with `q=<text>`, `format=geojson`, `polygon_geojson=1`, `accept-language=en`, and a small `limit`.

- **Confirmed:** the response is a FeatureCollection with a `licence` field and a `bbox`. Feature properties include `osm_type`, `osm_id`, `name`, `display_name`, `category`, `type`, `addresstype`, and `importance`.
- **Confirmed:** without `accept-language=en`, `name` is the local name ("Lisboa"). With it, `name` is the English name ("Lisbon").

**Usage policy. This is a shared free service; follow it strictly.**

- Send an identifying `User-Agent` (application name and a contact or project URL).
- At most one request per second.
- Cache every response. Never repeat a query that is already cached.
- No bulk or automated batch geocoding.

**Use.**

- Prefer the first result whose geometry is a Polygon or MultiPolygon. Many results are points, which cannot define a region.
- If no result has a polygon, stop and tell the user to try a more specific name, `--bbox`, or `--geojson`.
- Show the full `display_name` of the place that was chosen so the user can see that "Springfield" resolved to the one they meant, and offer a way to pick a different candidate.

**License.** Open Database License. Credit "© OpenStreetMap contributors".

## Country lookup: Natural Earth (bundled)

A custom shape or a named place can cross borders, and the tool needs to know which per-country Kontur files to load. Bundle the Natural Earth admin-0 countries layer at low resolution (1:50m or 1:110m) in `assets/countries/` and intersect the region with it.

- Natural Earth is public domain.
- Its `ISO_A3` and `ISO_A2` fields contain `-99` for a few countries (France and Norway among them). Use the `_EH` variants or `ADM0_A3`, and check by hand that France and Norway resolve.
- Use it only for this lookup. It is too coarse to clip or frame a map.
- Three entries in the 1:50m layer have no ISO2 code at all: Somaliland, Northern Cyprus, and Siachen Glacier. A region that touches one of them stops with `PopulationDataMissingError`, because Kontur files are named by ISO2.
- Natural Earth includes France's overseas departments inside France, but lists the US territories as separate entries.

## User-supplied shapes

- `--geojson PATH`: any Polygon or MultiPolygon, or a FeatureCollection of them (dissolve to one shape). Assume EPSG:4326 as the GeoJSON standard requires. Reject points and lines with a clear message.
- `--bbox WEST,SOUTH,EAST,NORTH` in degrees.

## Attribution and metadata

Every render writes a sidecar file next to the image (`<name>.json`) and embeds the same text in the PNG metadata:

- population dataset name, release date, and license
- boundary source and license
- region as resolved (name, source, identifier)
- projection, pixel size, style used, popmap version
- total population inside the region, which is also printed at the end of the run as a sanity check

The image itself can carry a small credit line (see `visual-style.md`). The README must state the attribution requirements for anyone publishing or selling prints.

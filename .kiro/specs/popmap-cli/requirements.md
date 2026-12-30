# Requirements Document

## Introduction

popmap is a Python command-line tool that turns a place name into a minimalist population density poster. A poster has a flat background, populated pixels colored by density, an optional title block, and an optional one-line credit. Nothing else is drawn. The visual targets are `docs/reference/brazil-mint.png` and `docs/reference/alabama-ember.png`.

This document covers three phases, built in order. Each phase leaves a working tool.

- **Phase 1 (Requirements 1 to 14):** a whole country from Kontur Population, rendered in the `mint` style with a title, to PNG.
- **Phase 2 (Requirements 15 to 21):** any region. Admin areas, named places, GeoJSON files, bounding boxes, regions that span several countries, and regions that cross the antimeridian.
- **Phase 3 (Requirements 22 to 31):** the style system. Five JSON presets, command-line overrides, saved user styles, extra scales, glow, title and credit controls, and a cached density grid so that restyling is fast.

A web UI, population sources other than Kontur, and PDF or SVG output are out of scope. The design must leave room for them, but no requirement here covers them.

Decisions made with the user during clarification:

- Far-flung parts of a resolved region are dropped by default using the Part Rule. `--all-parts` keeps everything. GeoJSON and bounding-box regions are always used as given.
- A `--country` render uses every hexagon in that country's Kontur file instead of clipping against the geoBoundaries outline. The outline is used for framing, orientation, and the Part Rule. All other region types are clipped by hexagon center.
- A missing Kontur file for a country that a region touches is an error.
- A region with no populated hexagons is an error.
- The credit line names the boundary source when the boundary's license requires attribution.
- `--save-style` refuses to overwrite an existing user style.

## Glossary

- **popmap**: the command-line tool as a whole, with entry point `popmap`.
- **Region_Resolver**: the stage that turns a Region_Request into a Region.
- **Population_Loader**: the stage that finds, downloads, reads, and selects Kontur hexagons for a Region.
- **Part_Selector**: the step that applies the Part Rule to a Region and its hexagons.
- **Gridder**: the stage that turns selected hexagons into a Density_Grid.
- **Renderer**: the stage that turns a Density_Grid, an Effective_Style, and title text into an image.
- **Style_Model**: the pydantic model that defines what a style is. It has no dependency on the command line or on file paths.
- **Style_Store**: the component that loads built-in presets and user styles, and saves, lists, shows, and deletes user styles.
- **Downloader**: the single HTTP module through which every network request is made.
- **Cache**: the keyed file cache in the platformdirs cache directory.
- **Region_Request**: what the user asked for. Exactly one of country, admin area, place, GeoJSON file, or bounding box.
- **Region**: a resolved region. Its polygon is in EPSG:4326, and it has a display name, the country codes it touches, a stable identity, and a boundary source and license.
- **Part**: one polygon of a Region whose shape is a MultiPolygon.
- **Cluster**: a set of Parts linked by gaps of less than 300 km. A gap of less than 300 km to any member of a Cluster makes a Part a member, so chains of islands join one Cluster.
- **Part Rule**: keep every Cluster that holds at least 10% of the Region's population; drop the rest. A hexagon belongs to the Cluster of the Part nearest its center, and is dropped if that Part is 300 km or more away.
- **Resolved_Region_Type**: a Region made from `--country`, `--admin1`, `--admin2`, or `--place`.
- **Hexagon**: one H3 resolution 8 cell from Kontur Population, with its population.
- **Kontur_File**: a per-country Kontur Population GeoPackage on HDX, named `kontur_population_{ISO2}_{YYYYMMDD}.gpkg.gz`.
- **Release_Date**: the `YYYYMMDD` date in a Kontur_File name.
- **Density_Grid**: a 2D array of people per km², with its projection, pixel size, and extent. It is exactly zero where nothing is populated.
- **Populated_Pixel**: a Density_Grid pixel whose density is greater than zero.
- **Map_Area**: the canvas area left after the title band and the margins are removed. There is no margin between the title band and the Map_Area.
- **Effective_Style**: the single Style_Model value used for a render, after a base style and command-line overrides are combined.
- **Built_In_Style**: a preset style shipped in `src/popmap/styles/presets/`.
- **User_Style**: a style saved as JSON in the `styles/` folder of the platformdirs config directory.
- **Sidecar**: the JSON metadata file written next to each image, named after the image with a `.json` extension.
- **Actionable_Error**: an error the user can fix. Examples are an unknown place, a missing polygon, a failed download, or an invalid style. popmap prints it as one line with a suggested fix, with no stack trace, and exits with code 1.
- **Reference_Laptop**: a laptop with 16 GB of RAM.
- **Short_Edge**: the smaller of the canvas width and height in pixels.
- **Long_Edge**: the larger of the canvas width and height in pixels.

## Requirements

### Requirement 1: Select a country (Phase 1)

**User Story:** As a poster maker, I want to name a country by code or English name, so that I can render it without looking up identifiers.

#### Acceptance Criteria

1. WHEN `--country` is given an ISO 3166-1 alpha-2 code, THE Region_Resolver SHALL resolve the country with that code.
2. WHEN `--country` is given an ISO 3166-1 alpha-3 code, THE Region_Resolver SHALL resolve the country with that code.
3. WHEN `--country` is given an English country name, THE Region_Resolver SHALL resolve the country whose name in the bundled Natural Earth layer matches, ignoring case and accents.
4. WHERE a Natural Earth country has `-99` in its `ISO_A2` or `ISO_A3` field, THE Region_Resolver SHALL use the `ISO_A2_EH`, `ISO_A3_EH`, or `ADM0_A3` field for that country.
5. WHEN a country is resolved, THE Region_Resolver SHALL fetch the geoBoundaries ADM0 boundary for its ISO alpha-3 code and use it as the Region polygon.
6. WHEN a country is resolved, THE Region_Resolver SHALL use the geoBoundaries `boundaryName` as the Region display name.
7. IF the `--country` value matches no country, THEN THE Region_Resolver SHALL raise an Actionable_Error that lists up to 5 of the closest country names.
8. IF geoBoundaries has no ADM0 boundary for the country, THEN THE Region_Resolver SHALL raise an Actionable_Error that names the country.

### Requirement 2: Find the Kontur file (Phase 1)

**User Story:** As a poster maker, I want popmap to find the newest population file for my country by itself, so that I never have to look up download links.

#### Acceptance Criteria

1. WHEN population data is needed for a country, THE Population_Loader SHALL query the HDX CKAN API for datasets in the `kontur` organization that belong to that country.
2. THE Population_Loader SHALL accept only resources whose file name matches `kontur_population_{ISO2}_{YYYYMMDD}`, where `{ISO2}` is the country's alpha-2 code.
3. WHEN several matching resources exist, THE Population_Loader SHALL choose the one with the latest Release_Date.
4. THE Population_Loader SHALL record the chosen Release_Date, the dataset name, and the dataset license for use in the cache key and the Sidecar.
5. THE Population_Loader SHALL take the download URL from the HDX API response, never from a hard-coded URL.
6. IF no matching resource exists for a country, THEN THE Population_Loader SHALL raise an Actionable_Error that names the country and its alpha-2 code.

### Requirement 3: Download safely (Phase 1)

**User Story:** As a poster maker on an unreliable connection, I want downloads to be safe and polite, so that an interruption never corrupts my cache.

#### Acceptance Criteria

1. THE Downloader SHALL send a `User-Agent` header that names popmap, its version, and a project URL on every request.
2. THE Downloader SHALL stream response bodies to disk instead of holding whole files in memory.
3. WHEN a request fails with a connection error, a timeout, HTTP 429, or an HTTP 5xx status, THE Downloader SHALL retry it up to 3 times with exponential backoff.
4. THE Downloader SHALL write each download to a temporary file and rename it to its final cache name only after the download is complete.
5. WHEN a Kontur_File download completes, THE Downloader SHALL decompress it and store the decompressed GeoPackage in the Cache.
6. IF a download is interrupted, THEN THE Cache SHALL contain no entry under the final name for that file.
7. IF a download still fails after the retries, THEN THE Downloader SHALL raise an Actionable_Error that names the URL host and suggests checking the network connection.
8. WHILE a download is in progress, THE Downloader SHALL report progress on stderr.

### Requirement 4: Cache and work offline (Phase 1)

**User Story:** As a poster maker, I want repeated renders to reuse what was already fetched, so that they are fast, work offline, and do not burden free services.

#### Acceptance Criteria

1. THE Cache SHALL store every fetched API response and file under the platformdirs cache directory.
2. WHEN a cached entry exists for a request, THE Downloader SHALL return the cached entry without making a network request.
3. WHEN a render command is repeated with the same region options, THE popmap SHALL complete without any network request.
4. THE Cache SHALL build each key from the inputs that determine the cached content, never from a display name alone.
5. IF a needed entry is not cached and the network is unavailable, THEN THE popmap SHALL raise an Actionable_Error that says which resource could not be fetched.

### Requirement 5: Inspect and clear the cache (Phase 1)

**User Story:** As a poster maker, I want to see and free the disk space popmap uses, so that large country files do not pile up unnoticed.

#### Acceptance Criteria

1. WHEN `popmap cache info` runs, THE popmap SHALL print the cache directory path, the total size, and the size of each kind of entry (population files, boundaries, place lookups, density grids, API metadata).
2. WHEN `popmap cache clear` runs, THE popmap SHALL delete every entry in the Cache without asking for confirmation.
3. WHEN `popmap cache clear` completes, THE popmap SHALL print the amount of disk space freed.
4. WHEN `popmap cache clear` runs, THE popmap SHALL leave User_Styles untouched.

### Requirement 6: Read only the needed hexagons (Phase 1)

**User Story:** As a poster maker, I want popmap to read only the part of a large file that it needs, so that big countries fit in memory.

#### Acceptance Criteria

1. WHEN reading a Kontur_File for a Region that does not come from `--country`, THE Population_Loader SHALL reproject the Region's bounding box to EPSG:3857 and pass it as a bounding-box filter to the reader. WHERE the Region comes from `--country`, THE Population_Loader SHALL read the whole file with no bounding-box filter.
2. THE Population_Loader SHALL check the coordinate reference system of every dataset it reads and convert explicitly, never assuming one.
3. WHERE the Region comes from `--country`, THE Population_Loader SHALL keep every Hexagon in that country's Kontur_File.
4. WHERE the Region does not come from `--country`, THE Population_Loader SHALL keep a Hexagon only when its center point lies inside the Region polygon.
5. THE Population_Loader SHALL never split a Hexagon or divide its population.
6. THE Population_Loader SHALL compute Hexagon area from H3 indexes with `h3.cell_area(cell, unit="km^2")`, never from Web Mercator geometry.
7. THE Population_Loader SHALL treat any Hexagon absent from a Kontur_File as having zero population.

### Requirement 7: Drop far-flung parts (Phase 1)

**User Story:** As a poster maker, I want the United States to render as the lower 48 and Brazil without its remote islands, so that the poster frames the part people recognize.

#### Acceptance Criteria

1. WHERE the Region is a Resolved_Region_Type and `--all-parts` is not given, THE Part_Selector SHALL group the Region's Parts into Clusters.
2. WHERE the Region is a Resolved_Region_Type and `--all-parts` is not given, THE Part_Selector SHALL keep only the Clusters that hold at least 10% of the Region's population.
3. WHERE the Region is a Resolved_Region_Type and `--all-parts` is not given, THE Part_Selector SHALL keep a Hexagon only when the Part nearest its center is in a kept Cluster and is less than 300 km away.
4. WHEN the Part_Selector drops one or more Clusters, THE popmap SHALL list each dropped Cluster's location and population on stderr.
5. WHEN the Part_Selector drops one or more Clusters, THE popmap SHALL record the dropped Clusters and their population in the Sidecar.
6. WHERE `--all-parts` is given, THE Part_Selector SHALL keep every Part and every selected Hexagon.
7. WHERE the Region comes from `--geojson` or `--bbox`, THE Part_Selector SHALL keep every Part and every selected Hexagon.
8. THE popmap SHALL use only the kept Parts for projection choice, orientation, and framing.

### Requirement 8: Choose a projection (Phase 1)

**User Story:** As a poster maker, I want shapes to look the way people expect, so that a country is recognizable at a glance.

#### Acceptance Criteria

1. WHERE the kept Parts span less than 6 degrees of longitude, THE Gridder SHALL use the UTM zone, northern or southern, that contains the center of their bounding box.
2. WHERE the kept Parts span 6 degrees of longitude or more, THE Gridder SHALL use a Lambert azimuthal equal-area projection centered on the center of their bounding box.
3. WHERE `--crs` is given, THE Gridder SHALL use that coordinate reference system instead of the automatic choice.
4. IF the `--crs` value is not accepted by pyproj, THEN THE popmap SHALL raise an Actionable_Error that quotes the value.
5. THE Gridder SHALL keep north pointing up on the canvas.

### Requirement 9: Size, orientation, and framing (Phase 1)

**User Story:** As a poster maker, I want the canvas to fit the region's shape automatically, so that wide regions are not squeezed onto a tall page.

#### Acceptance Criteria

1. WHILE `--orientation` is `auto` (the default), WHEN the projected width of the kept Parts is more than 1.2 times their projected height, THE popmap SHALL use a landscape canvas of 4500 × 3600 pixels.
2. WHILE `--orientation` is `auto` (the default), WHEN the projected width of the kept Parts is 1.2 times their projected height or less, THE popmap SHALL use a portrait canvas of 3600 × 4500 pixels.
3. WHERE `--orientation portrait` is given, THE popmap SHALL use a 3600 × 4500 pixel canvas.
4. WHERE `--orientation landscape` is given, THE popmap SHALL use a 4500 × 3600 pixel canvas.
5. WHERE `--width` and `--height` are given, THE popmap SHALL use exactly that canvas size and ignore `--orientation`.
6. IF only one of `--width` and `--height` is given, THEN THE popmap SHALL raise an Actionable_Error that asks for both.
7. WHERE `--preview` is given, THE popmap SHALL use the same orientation as the full render with each canvas edge divided by 4.
8. WHILE the title block is shown, THE popmap SHALL reserve a band of 10% of the canvas height for it, at the top or bottom according to the title position.
9. THE popmap SHALL set the margin on each side of the Map_Area to 5% of the Short_Edge, except the side that touches the title band, which has no margin.
10. THE Gridder SHALL scale the projected bounding box of the kept Parts to the largest size that fits inside the Map_Area, centered, with the aspect ratio preserved.
11. THE Gridder SHALL frame on the kept Parts' boundary, not on the extent of Populated_Pixels.
12. THE popmap SHALL record the orientation used in the Sidecar.

### Requirement 10: Build the density grid (Phase 1)

**User Story:** As a poster maker, I want every colored pixel to show a true density, so that the poster is honest about where people live.

#### Acceptance Criteria

1. THE Gridder SHALL express density in people per km² of true ground area.
2. WHEN the ground area of one pixel is smaller than the mean area of the selected Hexagons, THE Gridder SHALL draw each Hexagon as its projected hexagonal footprint, with density equal to the Hexagon's population divided by the true ground area of the pixels the footprint covers.
3. WHEN the ground area of one pixel is equal to or larger than the mean area of the selected Hexagons, THE Gridder SHALL set each pixel's density to the total population of the Hexagons whose centers fall in that pixel, divided by the pixel's ground area.
4. THE Gridder SHALL produce a Density_Grid whose sum of density multiplied by pixel ground area equals the population of the selected Hexagons within 0.5%.
5. THE Gridder SHALL set every pixel that no selected Hexagon contributes to exactly zero.
6. THE Gridder SHALL never blur, interpolate, smooth, or fill the Density_Grid.
7. WHEN a Hexagon's width on the canvas is 8 pixels or more, THE popmap SHALL warn on stderr that individual hexagons will be clearly visible, and still render.
8. IF the Region contains no populated Hexagons after selection, THEN THE popmap SHALL raise an Actionable_Error that names the Region and write no image.
9. IF a selected Hexagon's center falls outside the map frame, THEN THE Gridder SHALL leave it out of the Density_Grid and report its population on stderr and in the Sidecar.

### Requirement 11: Scale and color with the log scale (Phase 1)

**User Story:** As a poster maker, I want cities and countryside to be visible together, so that dense cities do not wash out small towns.

#### Acceptance Criteria

1. THE Renderer SHALL exclude zero pixels from every statistic used for scaling.
2. WHILE the scale is `log`, THE Renderer SHALL map each Populated_Pixel to a value `t` from 0 to 1, linear in `log10(density)` between the low and high clip percentiles of the Populated_Pixels.
3. THE Renderer SHALL clamp `t` to the range 0 to 1.
4. THE Renderer SHALL apply `t = t ** gamma` after scaling.
5. THE Renderer SHALL color each Populated_Pixel by interpolating in OKLab through the style's color stops, spaced evenly from `t = 0` to `t = 1`.
6. THE Renderer SHALL color every pixel with zero density with the background color.
7. THE Renderer SHALL color every Populated_Pixel with a stop color or an interpolated color, never the background color, so the sparsest settlement differs from empty land.
8. THE Renderer SHALL produce a `t` value that never decreases as density increases.
9. THE Renderer SHALL use the `mint` style in Phase 1, matching the values in `visual-style.md`.

### Requirement 12: Title block (Phase 1)

**User Story:** As a poster maker, I want the poster to carry an elegant title like the references, so that it is ready to frame.

#### Acceptance Criteria

1. WHILE the title is shown, THE Renderer SHALL draw two centered lines in the title band: the lead-in `Population Density of` and, below it, the region name in capitals.
2. THE Renderer SHALL draw the name line with letter-spacing equal to the style's tracking (default 0.25 em), placing glyphs one by one and measuring the full width first so the line is centered.
3. THE Renderer SHALL draw the lead-in smaller than the name, in the style's lead-in color.
4. THE Renderer SHALL draw both lines with the bundled open-license Didone-style serif font.
5. THE popmap SHALL ship the bundled font's license file alongside the font.
6. THE Renderer SHALL scale title, lead-in, and margin sizes with the Short_Edge.
7. IF the name line is wider than the canvas minus its margins at the default size, THEN THE Renderer SHALL reduce the name's font size until it fits, without wrapping or truncating it.
8. WHERE `--title TEXT` is given, THE Renderer SHALL use TEXT in capitals as the name line.

### Requirement 13: Credit line (Phase 1)

**User Story:** As a poster maker who may publish prints, I want the required attribution on the image, so that I meet the data licenses.

#### Acceptance Criteria

1. WHILE the credit is shown (the default), THE Renderer SHALL draw one line in small, muted type centered at the bottom margin.
2. THE popmap SHALL begin the credit text with `Data: Kontur Population`.
3. WHERE the boundary license requires attribution, THE popmap SHALL append `· Boundary: ` and the boundary credit to the credit text: `geoBoundaries` for geoBoundaries boundaries and `© OpenStreetMap contributors` for Nominatim boundaries.
4. WHERE the boundary is public domain or CC0, or comes from `--geojson` or `--bbox`, THE popmap SHALL omit the boundary credit from the image.
5. THE popmap SHALL record the full attribution for population and boundary data in the Sidecar in every case.

### Requirement 14: Output, metadata, and command-line behavior (Phase 1)

**User Story:** As a poster maker, I want predictable files and clear messages, so that I can script popmap and trust its output.

#### Acceptance Criteria

1. WHEN a render succeeds, THE popmap SHALL write a PNG of exactly the canvas size to the `--out` path.
2. WHERE `--out` is not given, THE popmap SHALL write the PNG to `./<region-slug>-<style-name>.png` in the current folder, with `-preview` added before the extension when `--preview` is given.
3. WHEN the output files already exist, THE popmap SHALL overwrite them without asking.
4. WHEN a render succeeds, THE popmap SHALL write a Sidecar next to the PNG.
5. THE Sidecar SHALL contain the population dataset name, Release_Date, and license; the boundary source and license; the Region name, source, and identifier; the projection; the pixel size; the orientation; the canvas size; the Effective_Style; the popmap version; and the total population drawn.
6. THE popmap SHALL embed the same metadata text in the PNG as text chunks.
7. THE popmap SHALL write no timestamp, random value, or machine-specific path into the image or its embedded metadata.
8. WHEN the same command runs on the same cached data, THE popmap SHALL produce a byte-identical PNG.
9. WHEN a render succeeds, THE popmap SHALL print the total population drawn on stderr.
10. WHEN a render succeeds, THE popmap SHALL print only the output PNG path on stdout.
11. WHILE a slow step runs (download, read, select, rasterize, render), THE popmap SHALL log its progress on stderr.
12. IF an Actionable_Error occurs, THEN THE popmap SHALL print one line naming the problem and a suggested fix on stderr, without a stack trace, and exit with code 1.
13. WHEN `--help` is given to `popmap` or any subcommand, THE popmap SHALL print usage text with at least one example command.
14. THE popmap SHALL render a whole large country, such as Brazil, the United States, or Russia, at the default canvas size on the Reference_Laptop with an estimated peak memory below 8 GB.
15. WHEN the estimated peak memory of a render exceeds 8 GB, THE popmap SHALL raise an Actionable_Error before rasterizing, giving the estimate and suggesting a smaller `--width` and `--height` or `--preview`.

### Requirement 15: Select one region option (Phase 2)

**User Story:** As a poster maker, I want popmap to reject contradictory region options, so that I always know which region was drawn.

#### Acceptance Criteria

1. THE popmap SHALL accept exactly one of these region selections per render: `--country` (optionally with `--admin1` and `--admin2`), `--place`, `--geojson`, or `--bbox`.
2. IF no region selection is given, THEN THE popmap SHALL raise an Actionable_Error that lists the region options.
3. IF more than one region selection is given, THEN THE popmap SHALL raise an Actionable_Error that names the conflicting options.
4. IF `--admin1` or `--admin2` is given without `--country`, THEN THE popmap SHALL raise an Actionable_Error that asks for `--country`.

### Requirement 16: Select states, provinces, counties, and districts (Phase 2)

**User Story:** As a poster maker, I want to render a state or a county by name, so that I can make posters of places smaller than a country.

#### Acceptance Criteria

1. WHEN `--admin1 NAME` is given, THE Region_Resolver SHALL fetch the geoBoundaries ADM1 file for the country and select the feature whose `shapeName` matches NAME, ignoring case and accents.
2. WHEN `--admin2 NAME` is given, THE Region_Resolver SHALL fetch the geoBoundaries ADM2 file for the country and select the feature whose `shapeName` matches NAME, ignoring case and accents.
3. WHEN `--admin2` and `--admin1` are both given, THE Region_Resolver SHALL consider only ADM2 features whose representative point lies inside the selected ADM1 feature.
4. WHEN an `--admin1` or `--admin2` value equals a geoBoundaries `shapeID` in the file, THE Region_Resolver SHALL select that feature.
5. IF the name matches no feature, THEN THE Region_Resolver SHALL raise an Actionable_Error that lists up to 5 of the closest names at that level.
6. IF the name matches more than one feature, THEN THE Region_Resolver SHALL raise an Actionable_Error that gives the number of matches, lists up to 10 of them (then "and N more") with each one's `shapeID` and, for ADM2, the ADM1 name that contains it, and suggests `--admin1` or a `shapeID`.
7. IF geoBoundaries has no file at the requested level for the country, THEN THE Region_Resolver SHALL raise an Actionable_Error that says the country has no boundaries at that level.
8. THE Region_Resolver SHALL use the selected feature's `shapeName` as the Region display name.
9. THE Region_Resolver SHALL record the boundary's source and license from the geoBoundaries metadata.

### Requirement 17: Select named places (Phase 2)

**User Story:** As a poster maker, I want to render a city by name, so that I do not need to find its boundary myself.

#### Acceptance Criteria

1. WHEN `--place TEXT` is given, THE Region_Resolver SHALL query Nominatim with TEXT, asking for GeoJSON polygons and English names.
2. THE Region_Resolver SHALL send at most one Nominatim request per second.
3. THE Region_Resolver SHALL cache every Nominatim response and never repeat a cached query.
4. THE Region_Resolver SHALL select the first result whose geometry is a Polygon or MultiPolygon.
5. WHERE `--place-result N` is given, THE Region_Resolver SHALL select the Nth result whose geometry is a Polygon or MultiPolygon.
6. WHEN a place is selected, THE popmap SHALL print the chosen result's full `display_name` on stderr.
7. WHEN a place is selected, THE popmap SHALL print up to 4 other polygon candidates, numbered for use with `--place-result`, on stderr.
8. THE Region_Resolver SHALL use the selected result's English `name` as the Region display name.
9. IF no result has a polygon geometry, THEN THE Region_Resolver SHALL raise an Actionable_Error that suggests a more specific name, `--bbox`, or `--geojson`.
10. IF `--place-result N` exceeds the number of polygon candidates, THEN THE Region_Resolver SHALL raise an Actionable_Error that states how many candidates exist.

### Requirement 18: Use a GeoJSON file (Phase 2)

**User Story:** As a poster maker, I want to supply my own shape, so that I can render areas that are not administrative units.

#### Acceptance Criteria

1. WHEN `--geojson PATH` is given, THE Region_Resolver SHALL read a Polygon, a MultiPolygon, a Feature of either, or a FeatureCollection of them, as EPSG:4326.
2. WHEN the GeoJSON holds several polygons, THE Region_Resolver SHALL dissolve them into one shape.
3. WHERE `--title` is not given, THE Region_Resolver SHALL use the file name without its extension, with `-` and `_` replaced by spaces, as the Region display name.
4. IF the file does not exist or is not valid GeoJSON, THEN THE Region_Resolver SHALL raise an Actionable_Error that names the file.
5. IF the GeoJSON contains Point or LineString geometries, or no polygon at all, THEN THE Region_Resolver SHALL raise an Actionable_Error that says only polygons define a region.
6. IF the GeoJSON coordinates lie outside longitude -180 to 180 or latitude -90 to 90, THEN THE Region_Resolver SHALL raise an Actionable_Error that says the file must be in EPSG:4326.

### Requirement 19: Use a bounding box (Phase 2)

**User Story:** As a poster maker, I want to render a rectangle of the map, so that I can frame an area quickly.

#### Acceptance Criteria

1. WHEN `--bbox WEST,SOUTH,EAST,NORTH` is given, THE Region_Resolver SHALL build a rectangular Region polygon from those degrees.
2. WHERE `--title` is not given with `--bbox`, THE Renderer SHALL omit the title block.
3. IF the value does not have exactly four numbers, THEN THE Region_Resolver SHALL raise an Actionable_Error that shows the expected format.
4. IF a longitude is outside -180 to 180, a latitude is outside -90 to 90, or SOUTH is not less than NORTH, THEN THE Region_Resolver SHALL raise an Actionable_Error that names the bad value.
5. WHEN WEST is greater than EAST, THE Region_Resolver SHALL treat the box as crossing the antimeridian.

### Requirement 20: Regions that span several countries (Phase 2)

**User Story:** As a poster maker, I want a shape that crosses a border to include everyone inside it, so that cross-border regions are complete.

#### Acceptance Criteria

1. WHERE the Region comes from `--place`, `--geojson`, or `--bbox`, THE Region_Resolver SHALL find every country the Region touches by intersecting it with the bundled Natural Earth country layer.
2. WHERE the Region comes from `--country`, `--admin1`, or `--admin2`, THE Region_Resolver SHALL use that country, plus any of its overseas territories that has a separate Kontur_File and whose extent the Region polygon intersects.
3. WHEN the Region touches several countries, THE Population_Loader SHALL load the Kontur_File of each country and combine the Hexagons.
4. WHEN the same H3 index appears in more than one Kontur_File, THE Population_Loader SHALL add the populations of those rows into one Hexagon, because each file holds only its own country's share of a hexagon that crosses a border.
5. IF any country the Region touches has no Kontur_File, THEN THE Population_Loader SHALL raise an Actionable_Error that names that country and suggests changing the shape to avoid it.
6. THE popmap SHALL record every Kontur_File used, with its Release_Date, in the Sidecar.
7. WHEN the Region touches no country, THE popmap SHALL raise the Actionable_Error for a Region with no populated Hexagons.

### Requirement 21: Regions that cross the antimeridian (Phase 2)

**User Story:** As a poster maker, I want Fiji, eastern Russia, and the Aleutians to render as one piece, so that they are not split across both edges of the poster.

#### Acceptance Criteria

1. WHEN a Region crosses the 180° meridian, THE Gridder SHALL compute the bounding-box center and longitude span across the antimeridian rather than across the prime meridian.
2. WHEN a Region crosses the 180° meridian, THE Gridder SHALL render it as one contiguous shape on the canvas.
3. WHEN a Region crosses the 180° meridian, THE Population_Loader SHALL read the Hexagons on both sides of the meridian.

### Requirement 22: The Style model (Phase 3)

**User Story:** As a poster maker, I want styles to be plain JSON with strict validation, so that a typo fails loudly instead of being ignored.

#### Acceptance Criteria

1. THE Style_Model SHALL define every field in the field table of `visual-style.md` with its type and default.
2. THE Style_Model SHALL require only `name`, giving every other field its default.
3. THE Style_Model SHALL accept colors in `#RGB` or `#RRGGBB` form, in any letter case.
4. IF a style contains an unknown field at any level, THEN THE Style_Model SHALL reject it.
5. IF a style has fewer than 2 or more than 9 stops, THEN THE Style_Model SHALL reject it.
6. IF a style has an invalid color, an out-of-range number, a `name` with characters other than letters, digits, `-` and `_`, or a low clip percentile that is not less than the high one, THEN THE Style_Model SHALL reject it.
7. IF a style is rejected, THEN THE popmap SHALL raise an Actionable_Error naming the field and the problem.
8. WHEN a Style_Model value is saved as JSON and loaded back, THE Style_Model SHALL produce an equal value.
9. THE Style_Model SHALL write JSON indented, with fields in the order of the table in `visual-style.md`.
10. THE Style_Model SHALL depend on nothing in the command-line or file-handling code.

### Requirement 23: Built-in presets (Phase 3)

**User Story:** As a poster maker, I want a few good-looking styles ready to use, so that I get a nice poster without tuning colors.

#### Acceptance Criteria

1. THE Style_Store SHALL provide the Built_In_Styles `mint`, `ember`, `ink`, `ocean`, and `dusk` with the values in `visual-style.md`.
2. THE popmap SHALL store each Built_In_Style as one JSON file named after the style in `src/popmap/styles/presets/`.
3. THE popmap SHALL use `mint` when no `--style` is given.
4. THE Style_Store SHALL load every Built_In_Style without a validation error.

### Requirement 24: Resolve a style by name or path (Phase 3)

**User Story:** As a poster maker, I want to use a style by name or by file path, so that styles made anywhere can be used directly.

#### Acceptance Criteria

1. WHEN `--style` names a User_Style, THE Style_Store SHALL load that User_Style.
2. WHEN `--style` names a Built_In_Style and no User_Style has that name, THE Style_Store SHALL load the Built_In_Style.
3. WHEN the `--style` value ends in `.json` or contains a path separator, THE Style_Store SHALL load the style from that file.
4. IF the `--style` value names no style and no file, THEN THE popmap SHALL raise an Actionable_Error that lists the available style names.
5. IF a style file cannot be read or is not valid JSON, THEN THE popmap SHALL raise an Actionable_Error that names the file.

### Requirement 25: Override style fields from the command line (Phase 3)

**User Story:** As a poster maker, I want to tweak a style for one render, so that I can try colors without editing files.

#### Acceptance Criteria

1. WHERE any of `--background`, `--stops`, `--scale`, `--clip LOW,HIGH`, `--gamma`, `--glow STRENGTH`, `--title-color`, `--lead-in-color`, or `--credit-color` is given, THE popmap SHALL replace that field of the base style for this render only.
2. THE popmap SHALL build the Effective_Style by applying the overrides to the base style and validating the result with the Style_Model.
3. THE popmap SHALL read the `--stops` value as a comma-separated list of colors, from low to high density.
4. IF an override value is invalid, THEN THE popmap SHALL raise an Actionable_Error naming the option and the problem.
5. THE popmap SHALL record the Effective_Style, not the base style, in the Sidecar.

### Requirement 26: Save a style (Phase 3)

**User Story:** As a poster maker, I want to save a style I tuned, so that I can reuse it by name later.

#### Acceptance Criteria

1. WHEN `--save-style NAME` is given with a render, THE Style_Store SHALL save the Effective_Style, with its `name` set to NAME, as `NAME.json` in the User_Style folder.
2. WHERE NAME equals a Built_In_Style name, THE Style_Store SHALL save the User_Style, which then takes precedence over the Built_In_Style.
3. IF a User_Style named NAME already exists, THEN THE Style_Store SHALL raise an Actionable_Error that suggests `popmap styles delete NAME` or another name, before any rendering starts.
4. IF NAME contains characters other than letters, digits, `-` and `_`, THEN THE Style_Store SHALL raise an Actionable_Error.
5. THE Style_Store SHALL write the style file atomically.

### Requirement 27: List, show, and delete styles (Phase 3)

**User Story:** As a poster maker, I want to manage my saved styles, so that I can see what I have and tidy up.

#### Acceptance Criteria

1. WHEN `popmap styles list` runs, THE popmap SHALL print every style's name, description, and whether it is built-in, user, or a user style that hides a built-in.
2. WHEN `popmap styles show NAME` runs, THE popmap SHALL print the style's JSON on stdout as the Style_Model would save it.
3. WHEN `popmap styles delete NAME` runs for a User_Style, THE Style_Store SHALL delete its file.
4. IF `popmap styles delete NAME` names a Built_In_Style with no User_Style of that name, THEN THE popmap SHALL raise an Actionable_Error saying built-in styles cannot be deleted.
5. IF `popmap styles show` or `popmap styles delete` names an unknown style, THEN THE popmap SHALL raise an Actionable_Error that lists the available names.

### Requirement 28: Quantile and linear scales and gamma (Phase 3)

**User Story:** As a poster maker, I want other ways to spread density across the palette, so that I can choose how cities and countryside balance.

#### Acceptance Criteria

1. WHILE the scale is `quantile`, THE Renderer SHALL set each Populated_Pixel's `t` to its rank among Populated_Pixels, scaled to 0 to 1.
2. WHILE the scale is `linear`, THE Renderer SHALL set `t` linear in density between the low and high clip percentiles of the Populated_Pixels.
3. WHILE the scale is `quantile`, THE Renderer SHALL ignore the clip percentiles.
4. THE Renderer SHALL produce a `t` value that never decreases as density increases, for every scale.
5. WHERE gamma is not 1.0, THE Renderer SHALL apply `t = t ** gamma` after scaling.

### Requirement 29: Glow (Phase 3)

**User Story:** As a poster maker using a dark style, I want cities to glow softly, so that the poster matches the ember reference.

#### Acceptance Criteria

1. WHERE glow strength is greater than 0, THE Renderer SHALL take the colored pixels whose `t` is above the glow threshold, blur them with a Gaussian whose radius is the glow radius times the Long_Edge, and add the result with a screen blend at the glow strength.
2. WHERE glow strength is 0, THE Renderer SHALL leave the colored image unchanged.
3. THE Renderer SHALL apply glow after coloring and never change the Density_Grid.

### Requirement 30: Title and credit controls (Phase 3)

**User Story:** As a poster maker, I want to control the text on the poster, so that I can change or remove it.

#### Acceptance Criteria

1. WHERE `--no-title` is given or the style's `title.show` is false, THE Renderer SHALL omit the title block and let the Map_Area use the title band.
2. WHERE `--lead-in TEXT` is given, THE Renderer SHALL use TEXT as the lead-in line.
3. WHERE the lead-in text is empty, THE Renderer SHALL omit the lead-in line.
4. WHERE `--title-position bottom` is given or the style's `title.position` is `bottom`, THE Renderer SHALL place the title block in a band at the bottom of the canvas, above the credit line.
5. WHERE `--font PATH` is given, THE Renderer SHALL draw the title block with that font file.
6. IF the `--font` file cannot be loaded as a font, THEN THE popmap SHALL raise an Actionable_Error that names the file.
7. WHERE `--no-credit` is given or the style's `credit.show` is false, THE Renderer SHALL omit the credit line from the image.
8. WHERE the credit line is omitted, THE popmap SHALL still record the attribution in the Sidecar.

### Requirement 31: Fast restyling with a cached grid (Phase 3)

**User Story:** As a poster maker, I want to change colors on a region I already rendered and see the result in seconds, so that tuning a style is quick.

#### Acceptance Criteria

1. WHEN a Density_Grid is built, THE popmap SHALL store it in the Cache under a key built from the Region identity, the Part Rule setting, every Kontur_File and Release_Date used, the projection option, the canvas options, whether a title band is reserved, and the grid format version.
2. WHEN a render needs a Density_Grid whose key is in the Cache, THE popmap SHALL load it without reading any Kontur_File.
3. WHEN only style, title text, or credit options change between two renders, THE popmap SHALL reuse the cached Density_Grid.
4. WHEN any input in the grid key changes, THE popmap SHALL build a new Density_Grid.
5. WHILE the Density_Grid for a region is cached, THE popmap SHALL complete a restyle at the default canvas size within 10 seconds on the Reference_Laptop.
6. IF a cached Density_Grid cannot be read, THEN THE popmap SHALL discard it, log a warning on stderr, and rebuild it.

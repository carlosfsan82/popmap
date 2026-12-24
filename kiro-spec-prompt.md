Create a feature spec named `population-poster-generator` for a new, empty project called popmap.

## Context

popmap is a Python command-line tool that turns a place name into a minimalist population density poster: a flat background, populated areas colored by density, an optional title, and nothing else. I have attached two reference posters (Brazil in a light mint style, Alabama in a dark ember style). They are also saved in `docs/reference/`. These are the visual target.

Read every file in `.kiro/steering/` before writing anything. They hold decisions I have already made and do not want reopened without a reason:

- `product.md`: what the tool is, its principles, what is in and out of scope
- `tech.md`: the stack, the engineering rules, and the (deliberately small) testing approach
- `structure.md`: module layout and the four pipeline stages
- `data-sources.md`: where population and boundary data come from and how to fetch them
- `visual-style.md`: rendering rules, the JSON style format, and the five presets

If you think one of those decisions is wrong, say so and explain why instead of quietly doing something different.

## Scope

This spec covers three phases, built in order. Each phase must leave a working tool.

**Phase 1: a country, one style.** `popmap render --country BRA` downloads and caches the data, and writes a PNG in the `mint` style with a title.

**Phase 2: any region.** States and provinces, counties and districts, named places such as cities, a GeoJSON file, or a bounding box, including regions that span several countries.

**Phase 3: the style system.** Five built-in presets stored as JSON, per-render color overrides from the command line, JSON style files that can be saved and reused, glow, and title and credit controls. Restyling a region that has already been rendered must be fast because the density grid is cached.

Not in this spec: a web UI, any population source other than Kontur, PDF or SVG output. The design must leave room for them (see `product.md`) but there should be no requirements or tasks for them. In particular, a later web UI will create and edit styles, so the `Style` model must not depend on the CLI or on file paths.

## The command-line interface I want

Treat this as the intended shape. Improve the names if you see a clearer option, and tell me what you changed.

```bash
# Phase 1
popmap render --country BRA
popmap render --country Brazil --out brazil.png --width 3600 --height 4800
popmap render --country BRA --preview              # quick low-resolution render

# Phase 2
popmap render --country USA --admin1 Alabama
popmap render --country USA --admin1 "North Carolina"      # wide region, landscape automatically
popmap render --country USA --admin1 "North Carolina" --orientation portrait
popmap render --country USA --admin1 "North Carolina" --admin2 Mecklenburg
popmap render --place "Lisbon, Portugal"
popmap render --geojson ./bay-area.geojson --title "Bay Area"
popmap render --bbox -74.3,40.4,-73.6,41.0 --title "New York"

# Phase 3
popmap render --country USA --admin1 Alabama --style ember
popmap render --country JPN --style ember --background "#000000" \
    --stops "#1B1B3A,#693668,#A74482,#F84AA7,#FF3562" --save-style neon
popmap render --country JPN --style neon --no-title --no-credit
popmap render --country JPN --style ./my-styles/neon-v2.json
popmap styles list
popmap styles show ember                           # prints the style's JSON
popmap styles delete neon

# Housekeeping
popmap cache info
popmap cache clear
```

`--country` accepts an ISO alpha-2 code, an ISO alpha-3 code, or an English country name.

## What the requirements need to cover

Write the requirements as user stories with EARS acceptance criteria. Cover at least these areas, and include the failure behavior for each, not only the success path:

1. **Region selection.** Each way of naming a region; exactly one way per command; name matching that ignores case and accents; what happens on no match, several matches, a place that has no polygon, a level of boundary a country does not have, an invalid GeoJSON file, an invalid bounding box.
2. **Population data.** Finding the right Kontur file for each country the region touches, choosing the newest release, downloading, caching, reading only what is needed, selecting hexagons by center point, combining several countries.
3. **Caching and offline use.** A repeated command makes no network requests. An interrupted download never corrupts the cache. The cache can be inspected and cleared.
4. **Projection and framing.** Automatic projection choice, the override, automatic portrait or landscape orientation from the projected shape and its overrides (`--orientation`, `--width`/`--height`), fitting the region inside the margins without distortion, antimeridian regions.
5. **Density grid.** The two rasterization cases in `visual-style.md`, people per km² from true hexagon area, exact zeros where unpopulated, no smoothing.
6. **Scaling and color.** Log, quantile, and linear scales; clip percentiles; gamma; OKLab interpolation through the stops; background only where density is zero.
7. **Styles.** Presets as JSON files, the JSON format and its validation (including rejection of unknown fields), command-line overrides, saving, listing, showing, deleting, loading from a file path, and the precedence between user styles and built-ins.
8. **Title, credit, and glow.** Everything in the title, credit, and glow sections of `visual-style.md`.
9. **Output.** PNG at the requested pixel size, the JSON metadata sidecar, embedded PNG metadata, the population total printed at the end, and deterministic output.
10. **Command-line behavior.** Progress on stderr, the output path on stdout, one-line actionable errors with a non-zero exit code, `--help` text with examples.
11. **Performance.** A large country at the default size on a 16 GB laptop; a restyle of a cached region in a few seconds; an early, clear failure when a render would not fit in memory.

Edge cases I specifically want handled in the requirements:

- A country with far-flung parts. The United States with Alaska and Hawaii, or France with its overseas departments, makes a poor poster when framed as a whole. Propose a default and an option (for example `--mainland`) and define the rule precisely.
- A region with no populated hexagons at all.
- A very small region where single hexagons are obvious. Warn and still render.
- A region name too long for the title at the default size.
- Countries where Natural Earth's ISO codes are `-99`.
- A custom shape that touches a country whose Kontur file cannot be found.

## What the design needs to include

- The four pipeline stages and the data types passed between them, as defined in `structure.md`, with the fields of each type.
- The `PopulationSource` interface, written so that a raster source such as WorldPop could implement it later.
- The `Style` pydantic model, with every field from the table in `visual-style.md`, and how presets, user styles, file paths, and command-line overrides are combined into one effective style.
- The grid cache: what the key is made of, the file format, and how staleness is detected.
- The exact rule that picks between the two rasterization cases, and how memory use is estimated before a render starts.
- A sequence diagram for one `popmap render` call on a cold cache and one on a warm cache.
- The error types and the message each produces.
- A short list of correctness properties. State them plainly; they guide the implementation. Only the ones listed in the testing section of `tech.md` get automated tests.
- A testing plan that matches `tech.md`: about a dozen tests plus one end-to-end smoke test, no network, no mocking libraries, no property-based testing. Manual review of the rendered maps at each checkpoint is the main verification.

Before the design is final, make one real request to each external service in `data-sources.md` and confirm the endpoints and field names. List anything that differs from that file.

## What the task list needs to look like

- Three groups, one per phase, in order.
- Small tasks, each naming the requirements it satisfies.
- Do not add a test sub-task to every task. Tests belong only in the few tasks that build the pieces named in `tech.md`'s testing section (rasterization, scaling and compositing, styles, and the smoke test). Every other task is verified by running it.
- Each phase ends with a checkpoint task that runs the test suite and the lint and type checks, runs the real commands below, and then stops so I can look at the images before the next phase starts.

Checkpoint commands:

- **Phase 1:** `popmap render --country BRA`. Compare with `docs/reference/brazil-mint.png`. Run it again and confirm that nothing is downloaded.
- **Phase 2:** `popmap render --country USA --admin1 Alabama` (portrait), `popmap render --country USA --admin1 "North Carolina"` (should come out landscape), one `--place` city, one `--bbox`, and one `--geojson` shape that crosses a national border.
- **Phase 3:** Alabama in `ember`, compared with `docs/reference/alabama-ember.png`; Brazil in all five presets; one render with custom `--stops` saved with `--save-style`, then reused by name and by its JSON file path. Report how long a restyle of a cached region takes.

## How to work with me

- Ask me about anything that is ambiguous before writing the requirements. Do not fill gaps with assumptions.
- Keep the tool minimal. Do not add features I have not asked for, such as extra output formats, a config file for defaults, or interactive prompts. If you think something is missing, list it at the end as a suggestion.
- Accuracy matters more than appearance. Nothing in the pipeline may invent, smooth, or interpolate population data.

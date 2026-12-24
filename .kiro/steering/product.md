---
inclusion: always
---

# Product: popmap

popmap is a command-line tool that generates minimalist population density posters. The user names a place (a country, a state or province, a county, a city, or any custom shape) and gets back a print-quality image showing where people live there, and nothing else.

## What the output looks like

Two reference images live in `docs/reference/`:

- `brazil-mint.png`: off-white background, pale mint to deep teal-navy, title at top.
- `alabama-ember.png`: near-black background, deep purple through magenta to pale gold, title at top.

Every output follows the same rules:

- The only thing drawn is population density. There are no borders, outlines, labels, streets, basemap, legend, scale bar, or north arrow.
- The region's shape is visible only because populated places are colored. Unpopulated land is the plain background color, the same as the area outside the region.
- A short title block is the only text on the map itself. It can be turned off.
- Dense cities must not wash out the countryside. Color is assigned on a log or quantile scale so small towns and rural settlement stay visible.

Full visual rules and the preset palettes are in `visual-style.md`.

## Who it is for

One person running it on their own machine to make wall art and shareable images. There are no accounts, no server, and no multi-user concerns.

## Product principles

1. **Accuracy first.** Every colored pixel comes from a real, citable population dataset. Never interpolate, smooth, invent, or fill in data to make a map look better. If data is missing or a download fails, stop with a clear error.
2. **Honest about the source.** The default dataset (Kontur Population) is a modeled grid derived from census counts, satellite-detected settlement, and building footprints. It is not a raw census table. Say so in the README and in the output metadata; do not describe the maps as "raw census data".
3. **Minimal by default.** When in doubt, draw less.
4. **Fast to restyle.** Getting data is slow; changing colors must be quick. Anything expensive is cached so a new style re-renders in seconds.
5. **Reproducible.** The same command on the same cached data produces the same image, byte for byte.

## Scope of this build (phases 1 to 3)

- Phase 1: render a whole country from Kontur Population in one preset style, from the command line, to PNG.
- Phase 2: any region. States and provinces, counties and districts, named places such as cities, a user-supplied GeoJSON file, or a bounding box. Regions that span more than one country.
- Phase 3: the style system. Several built-in presets, custom colors from the command line, JSON style files the user can save and reuse, optional glow, and title controls.

## Out of scope for now

Do not build these, but do not design them out either:

- A web UI with live preview (phase 4). It will let users create and edit styles in the browser. That is why style files are JSON and why the `Style` model must stay independent of the CLI.
- Other population sources: WorldPop 100m, GHSL, US Census blocks (phase 5). The population source must sit behind an interface so these can be added without touching the renderer.
- PDF or SVG export and named print sizes (phase 5).

## Known limitation to document

Kontur hexagons are roughly 0.7 km² each. Country and state maps look sharp. City maps will look coarse until a finer dataset is added in phase 5. The tool should warn when the region is small enough that individual hexagons will be clearly visible, and still render.

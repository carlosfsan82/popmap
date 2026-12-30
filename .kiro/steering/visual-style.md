---
inclusion: always
---

# Visual style

The targets are the two posters in `docs/reference/`. When a rule here and the reference images disagree, the images win; update this file.

## What is on the page

1. A flat background color filling the whole image.
2. The density layer: populated pixels colored by density. Nothing else marks the region.
3. An optional title block.
4. An optional one-line credit in small type at the bottom edge.

Never draw: borders, coastlines, outlines, a fill for unpopulated land, roads, rivers, labels, legend, scale bar, north arrow, graticule, drop shadows.

## Layout

- Orientation is chosen automatically by default (`--orientation auto`). After the region is projected, compare the width and height of its projected boundary. If the width is more than 1.2 times the height, use a landscape canvas, 4500 × 3600 px. Otherwise use a portrait canvas, 3600 × 4500 px (4:5). Measure the projected shape, never latitude and longitude, because degrees of longitude shrink away from the equator. The 1.2 threshold keeps roughly square regions (Colorado, for example) in portrait.
- `--orientation portrait` or `--orientation landscape` forces one or the other. `--width` and `--height` override orientation entirely and set an exact size.
- `--preview` uses the same orientation as the full render, at lower resolution.
- Title, lead-in, credit, and margin sizes scale with the canvas's short edge, so text looks the same in either orientation.
- The orientation used is recorded in the metadata sidecar.
- North is up.
- The title block sits in the top band (about the top 10% of the height), centered. With the title off, the map uses that space.
- The map is scaled to fit the remaining area inside a margin (default 5% of the short edge on each side), centered, aspect ratio preserved. It is never stretched. There is no margin between the title band and the map, because the band already has empty space around the title.
- Frame on the region's boundary, not on the extent of populated pixels, so a region with an empty corner is still positioned correctly.

## Projection

Shapes must look the way people expect them to.

- Small regions (roughly under 6° of longitude wide): the UTM zone containing the region's center.
- Larger regions: Lambert azimuthal equal-area centered on the region's center.
- `--crs` overrides the choice with any CRS pyproj accepts.
- Regions that cross the antimeridian (Fiji, eastern Russia, the Aleutians) must render as one piece, not split across both edges.

## From hexagons to pixels

Density is people per km². There are two cases, decided by comparing a pixel's ground size with a hexagon's size:

- **Pixels smaller than hexagons** (states, cities): each hexagon is drawn as its true hexagonal footprint, filled with its density. The hexagon texture is visible at close range and that is correct.
- **Pixels larger than hexagons** (big countries): a pixel's density is the total population of the hexagons whose centers fall in it, divided by the pixel's ground area.

Do not blur, interpolate, or otherwise smooth the data layer. The fine speckle in the reference images is the data. Pixels with no population are exactly zero and stay background.

## Density to color

1. **Scale** populated pixels to a 0 to 1 value `t`. Zero pixels are excluded from every statistic.
   - `log` (default): `t` is linear in `log10(density)` between a low and high clip value. The clip values are percentiles of the populated pixels (defaults 1 and 99.8).
   - `quantile`: `t` is the pixel's rank among populated pixels. Gives the most even use of the palette.
   - `linear`: for completeness; cities will dominate.
2. **Gamma**: `t = t ** gamma` (default 1.0). Below 1 brightens the countryside; above 1 emphasizes cities.
3. **Color**: interpolate through the style's color stops, evenly spaced from `t = 0` to `t = 1`. Interpolate in OKLab so mid-tones do not go muddy. This is a short pure function; no extra dependency is needed.
4. **Composite**: zero pixels take the background color. Every populated pixel takes at least the first stop, so the sparsest settlement is still distinguishable from empty land.

Two of these rules get automated tests (see `tech.md`): `t` never decreases as density increases, and a pixel is background if and only if its density is zero (before glow). Everything else is judged by eye.

## Glow

Optional, intended for dark styles. Take the brightest part of the density layer (above a threshold in `t`), blur it with a Gaussian whose radius is a fraction of the image's long edge, and add it back with a screen blend at the given strength. Strength 0 disables it and leaves the image unchanged. Glow is a display effect applied after coloring; it never feeds back into the data.

## Title block

Matches the references: two centered lines.

- Line 1, the lead-in: `Population Density of`, mixed case, small, muted color.
- Line 2, the name: the region's name in capitals, large, with wide letter-spacing (about 0.25 em).
- Typeface: a high-contrast Didone-style serif. Bundle one open-license font such as Bodoni Moda or Playfair Display (both published under the SIL Open Font License; include the license file). `--font PATH` uses the user's own font file.
- Pillow has no letter-spacing option. Draw the name glyph by glyph, advancing by each glyph's width plus the tracking, and measure the total first so the line can be centered.
- If the name is too wide for the canvas, reduce its size to fit. Never wrap or truncate it.
- Options: custom title text, custom lead-in text, title at top or bottom, title off.

## Credit line

One short line in very small, muted type, centered at the bottom margin, for example `Data: Kontur Population`. On by default because the dataset license requires attribution; `--no-credit` removes it from the image (the metadata sidecar always keeps it).

## Style files

A style is a JSON file. Every field except `name` has a default, so a style can be as short as a name, a background, and a list of stops.

```json
{
  "name": "ember",
  "description": "Near-black with purple, magenta, and gold",
  "background": "#0A0A0C",
  "stops": ["#3B1159", "#631C7C", "#9A2D7F", "#E0556A", "#F8A14E", "#FDE89A"],
  "scale": "log",
  "clip_percentiles": [1.0, 99.8],
  "gamma": 1.4,
  "glow": {
    "strength": 0.2,
    "radius": 0.004,
    "threshold": 0.6
  },
  "title": {
    "show": true,
    "position": "top",
    "lead_in": "Population Density of",
    "color": "#ECE7E1",
    "lead_in_color": "#9B958F",
    "tracking": 0.25
  },
  "credit": {
    "show": true,
    "color": "#5A5650"
  }
}
```

JSON has no comments, so the field reference lives here and in the pydantic model's field descriptions:

| Field | Type | Default | Notes |
|---|---|---|---|
| `name` | string | required | Letters, digits, `-` and `_`. Also the file name. |
| `description` | string | `""` | Shown by `popmap styles list`. |
| `background` | color | `#F1F1EE` | |
| `stops` | list of colors | the `mint` stops | 2 to 9 colors, low density to high. |
| `scale` | `log`, `quantile`, `linear` | `log` | |
| `clip_percentiles` | two numbers | `[1.0, 99.8]` | Low then high, each 0 to 100. Used by `log` and `linear`. |
| `gamma` | number | `1.0` | Greater than 0. |
| `glow.strength` | number | `0` | 0 to 1. 0 disables glow. |
| `glow.radius` | number | `0.004` | Fraction of the image's long edge. |
| `glow.threshold` | number | `0.6` | Only `t` above this glows. 0 to 1. |
| `title.show` | boolean | `true` | |
| `title.position` | `top`, `bottom` | `top` | |
| `title.lead_in` | string | `Population Density of` | Empty string hides the lead-in line. |
| `title.color` | color | `#262B36` | The region name. |
| `title.lead_in_color` | color | `#8A8D93` | |
| `title.tracking` | number | `0.25` | Letter-spacing in em. |
| `credit.show` | boolean | `true` | |
| `credit.color` | color | `#9A9C9F` | |

Validation: colors are `#RGB` or `#RRGGBB`, case-insensitive; unknown fields are rejected (pydantic `extra="forbid"`) so a misspelled key fails loudly instead of being ignored; out-of-range values are rejected. A bad file produces one message naming the field and the problem.

Saving writes indented JSON with fields in the order of the table above, so saved files are easy to read and diff.

## Built-in presets

The hex values are starting points chosen by eye from the references. Tune `mint` and `ember` by rendering Brazil and Alabama and comparing side by side with the reference images.

| Name | Background | Stops, low to high | Gamma | Glow | Title / lead-in color |
|---|---|---|---|---|---|
| `mint` | `#F1F1EE` | `#CFE9E0` `#9AD1C4` `#5FB0A8` `#2F7F8F` `#1B4F72` `#12284C` | 0.9 | 0 | `#262B36` / `#8A8D93` |
| `ember` | `#0A0A0C` | `#3B1159` `#631C7C` `#9A2D7F` `#E0556A` `#F8A14E` `#FDE89A` | 1.4 | 0.2 | `#ECE7E1` / `#9B958F` |
| `ink` | `#F5F2EC` | `#CDC8BE` `#A8A49B` `#6B6862` `#33312E` `#0E0E0E` | 1.0 | 0 | `#1A1A1A` / `#8C8880` |
| `ocean` | `#061423` | `#0F3554` `#14607A` `#1E96A0` `#6FD0C0` `#E6FBF2` | 1.0 | 0.25 | `#E3EEF2` / `#7F97A6` |
| `dusk` | `#101522` | `#2D375D` `#4B4A7F` `#8E5F96` `#D98682` `#F8D3A2` | 1.0 | 0.2 | `#EDE6DF` / `#8E8A99` |

All presets use the `log` scale with clip percentiles `[1.0, 99.8]`. `ember` uses gamma 1.4 so rural settlement stays purple and only city cores reach orange and gold, as in the Alabama reference.

`mint` matches the Brazil reference and is the default style. `ember` matches the Alabama reference. Each preset is one JSON file in `src/popmap/styles/presets/`.

## Custom colors

- Any style field can be overridden for a single render from the command line (at least: background, stops, scale, gamma, glow strength, title colors).
- `--save-style NAME` saves the effective style, after overrides, as `NAME.json` in the user styles folder. It can then be used by name like a preset.
- `--style` accepts either a style name or a path to a `.json` file, so a style file made elsewhere (by hand, or later by the web editor) can be used directly.

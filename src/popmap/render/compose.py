"""DensityGrid + style → PIL image: background, colored map frame, title block."""

from pathlib import Path

import numpy as np
import numpy.typing as npt
from PIL import Image

from popmap.geo.rasterize import DensityGrid
from popmap.render.colormap import build_lut, hex_to_rgb
from popmap.render.effects import glow
from popmap.render.scale import scale
from popmap.render.typography import TitleText, draw_credit, draw_title
from popmap.settings import MARGIN_FRACTION, TITLE_BAND_FRACTION
from popmap.styles.model import Style


def colorize(
    t: npt.NDArray[np.float32],
    populated: npt.NDArray[np.bool_],
    lut: npt.NDArray[np.uint8],
    background: str,
) -> npt.NDArray[np.uint8]:
    """(rows, cols, 3) uint8: populated pixels take lut[round(t·(n-1))], others the background."""
    rgb = np.empty((*t.shape, 3), dtype=np.uint8)
    rgb[:] = hex_to_rgb(background)
    rgb[populated] = lut[np.rint(t[populated] * (len(lut) - 1)).astype(np.intp)]
    return rgb


def render(grid: DensityGrid, style: Style, text: TitleText, font: Path | None) -> Image.Image:
    """Background canvas, the colored map frame beside the title band, then title and credit."""
    w, h = grid.canvas
    img = Image.new("RGB", (w, h), hex_to_rgb(style.background))
    populated = grid.density > 0
    t = scale(grid.density, style.scale, style.clip_percentiles, style.gamma)
    rgb = colorize(t, populated, build_lut(style.stops), style.background)
    g = style.glow
    rgb = glow(rgb, t, g.strength, g.radius, g.threshold, max(w, h))
    short = min(w, h)
    margin = round(MARGIN_FRACTION * short)
    band = round(TITLE_BAND_FRACTION * h) if grid.title_band else 0
    top = style.title.position == "top"
    # The frame's margin rows overlap the inner edge of the band, so the map meets the band.
    img.paste(Image.fromarray(rgb, "RGB"), (0, band - margin if top and band else 0))
    if text.name and band:
        # A bottom band stops one margin short of the edge, leaving the credit line room below.
        box = (0, 0, w, band) if top else (0, h - band, w, h - margin)
        draw_title(
            img,
            box,
            text.name,
            style.title.lead_in,
            style.title.color,
            style.title.lead_in_color,
            style.title.tracking,
            font,
        )
    if style.credit.show:
        draw_credit(img, text.credit, style.credit.color, short, margin, font)
    return img

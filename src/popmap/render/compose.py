"""DensityGrid + style → PIL image: background, colored map frame, title block."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import numpy.typing as npt
from PIL import Image

from popmap.geo.rasterize import DensityGrid
from popmap.render.colormap import build_lut, hex_to_rgb
from popmap.render.scale import scale
from popmap.render.typography import TitleText, draw_credit, draw_title
from popmap.settings import MARGIN_FRACTION


# ponytail: temporary until Style model (task 3.2)
@dataclass(frozen=True)
class PhaseOneStyle:
    name: str
    background: str
    stops: tuple[str, ...]
    scale: Literal["log", "quantile", "linear"]
    clip_percentiles: tuple[float, float]
    gamma: float
    lead_in: str
    title_color: str
    lead_in_color: str
    tracking: float
    credit_color: str


MINT = PhaseOneStyle(
    name="mint",
    background="#F1F1EE",
    stops=("#CFE9E0", "#9AD1C4", "#5FB0A8", "#2F7F8F", "#1B4F72", "#12284C"),
    scale="log",
    clip_percentiles=(1.0, 99.8),
    gamma=0.9,
    lead_in="Population Density of",
    title_color="#262B36",
    lead_in_color="#8A8D93",
    tracking=0.25,
    credit_color="#9A9C9F",
)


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


def render(
    grid: DensityGrid, style: PhaseOneStyle, text: TitleText, font: Path | None
) -> Image.Image:
    """Background canvas, the colored map frame below the title band, then title and credit."""
    w, h = grid.canvas
    img = Image.new("RGB", (w, h), hex_to_rgb(style.background))
    populated = grid.density > 0
    t = scale(grid.density, style.scale, style.clip_percentiles, style.gamma)
    rgb = colorize(t, populated, build_lut(style.stops), style.background)
    # Glow goes here (task 3.8).
    band = h - grid.density.shape[0]
    img.paste(Image.fromarray(rgb, "RGB"), (0, band))  # title at top; bottom arrives in 3.9
    if text.name and band:
        draw_title(
            img,
            (0, 0, w, band),
            text.name,
            style.lead_in,
            style.title_color,
            style.lead_in_color,
            style.tracking,
            font,
        )
    short = min(w, h)
    draw_credit(img, text.credit, style.credit_color, short, round(MARGIN_FRACTION * short), font)
    return img

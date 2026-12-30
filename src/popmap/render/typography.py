"""Title block and credit line. Sizes are fractions of the canvas's short edge."""

import math
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from popmap.errors import FontError
from popmap.settings import MARGIN_FRACTION

FONT = Path(__file__).parent.parent / "assets" / "fonts" / "BodoniModa-Medium.ttf"

# Starting values; tune by eye against docs/reference/.
NAME_SIZE = 0.048
LEAD_IN_SIZE = 0.020
CREDIT_SIZE = 0.009
LINE_GAP = 0.008


@dataclass(frozen=True)
class TitleText:
    name: str | None  # already upper-cased; None = no title
    credit: str


def credit_text(boundary_credit: str | None) -> str:
    """The image credit line. boundary_credit is None when the boundary license needs none."""
    data = "Data: Kontur Population"
    return f"{data} · Boundary: {boundary_credit}" if boundary_credit else data


def load_font(path: Path | None, size: int) -> ImageFont.FreeTypeFont:
    """The font file at `path` (default: the bundled font) at `size` px; FontError if unusable."""
    try:
        return ImageFont.truetype(str(path or FONT), max(1, size))
    except OSError:
        raise FontError(
            f"Cannot load font file {path}.", "Pass a .ttf, .otf, or .ttc file."
        ) from None


def tracked_width(font: ImageFont.FreeTypeFont, text: str, tracking_px: float) -> float:
    """Width of text drawn glyph by glyph, with tracking between glyphs (not after the last)."""
    return sum(font.getlength(ch) for ch in text) + tracking_px * max(0, len(text) - 1)


def _draw_tracked(
    draw: ImageDraw.ImageDraw,
    cx: float,
    baseline: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    tracking_px: float,
    fill: str,
) -> None:
    x = cx - tracked_width(font, text, tracking_px) / 2
    for ch in text:
        draw.text((x, baseline), ch, font=font, fill=fill, anchor="ls")
        x += font.getlength(ch) + tracking_px


def draw_title(
    img: Image.Image,
    band_box: tuple[int, int, int, int],
    name: str,
    lead_in: str,
    color: str,
    lead_in_color: str,
    tracking: float,
    font_path: Path | None = None,
) -> None:
    """Draw the lead-in (if not empty) and the name, centered as one block in band_box.

    band_box is (left, top, right, bottom) in canvas pixels. tracking is in em. The name is
    shrunk until it fits inside the canvas width minus both margins; never wrapped or cut.
    """
    w, h = img.size
    short = min(w, h)
    available = w - 2 * round(MARGIN_FRACTION * short)
    name = name.upper()

    size = round(NAME_SIZE * short)
    name_font = load_font(font_path, size)
    while size > 1 and (width := tracked_width(name_font, name, tracking * size)) > available:
        size = min(size - 1, math.floor(size * available / width))
        name_font = load_font(font_path, size)
    tracking_px = tracking * size

    # Vertical extents from ink bounds relative to each baseline ("ls" anchor).
    _, name_top, _, name_bottom = name_font.getbbox(name, anchor="ls")
    lead_font = load_font(font_path, round(LEAD_IN_SIZE * short))
    lead_top: float = 0
    lead_bottom: float = 0
    gap = 0
    if lead_in:
        _, lead_top, _, lead_bottom = lead_font.getbbox(lead_in, anchor="ls")
        gap = round(LINE_GAP * short)
    block = (lead_bottom - lead_top) + gap + (name_bottom - name_top)

    left, top, right, bottom = band_box
    cx = (left + right) / 2
    y = top + (bottom - top - block) / 2  # top of the block's ink
    draw = ImageDraw.Draw(img)
    if lead_in:
        draw.text((cx, y - lead_top), lead_in, font=lead_font, fill=lead_in_color, anchor="ms")
        y += (lead_bottom - lead_top) + gap
    _draw_tracked(draw, cx, y - name_top, name, name_font, tracking_px, color)


def draw_credit(
    img: Image.Image,
    text: str,
    color: str,
    short_edge: int,
    margin: int,
    font_path: Path | None = None,
) -> None:
    """One small line, centered, with its baseline at H - margin/2."""
    w, h = img.size
    font = load_font(font_path, round(CREDIT_SIZE * short_edge))
    ImageDraw.Draw(img).text((w / 2, h - margin / 2), text, font=font, fill=color, anchor="ms")

"""The Style model: the single source of truth for what a style is.

Fields follow the order of the table in `visual-style.md`, so saved JSON is easy to read and diff.
No CLI or file-path concerns live here; a future web editor uses the same model.
Defaults are passed as `default=` so type checkers see them (dataclass_transform rule).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

HEX = r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$"
Color = Annotated[str, StringConstraints(pattern=HEX)]

MINT_STOPS: tuple[str, ...] = ("#CFE9E0", "#9AD1C4", "#5FB0A8", "#2F7F8F", "#1B4F72", "#12284C")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Glow(_Strict):
    strength: float = Field(default=0.0, ge=0, le=1, description="0 to 1. 0 disables glow.")
    radius: float = Field(
        default=0.004, gt=0, le=0.1, description="Fraction of the image's long edge."
    )
    threshold: float = Field(
        default=0.6, ge=0, le=1, description="Only t above this glows. 0 to 1."
    )


class Title(_Strict):
    show: bool = Field(default=True, description="Draw the title block.")
    position: Literal["top", "bottom"] = Field(
        default="top", description="Band for the title block."
    )
    lead_in: str = Field(
        default="Population Density of", description="Empty string hides the lead-in line."
    )
    color: Color = Field(default="#262B36", description="The region name.")
    lead_in_color: Color = Field(default="#8A8D93", description="The lead-in line.")
    tracking: float = Field(default=0.25, ge=0, le=2, description="Letter-spacing in em.")


class Credit(_Strict):
    show: bool = Field(default=True, description="Draw the credit line in the image.")
    color: Color = Field(default="#9A9C9F", description="The credit line.")


class Style(_Strict):
    name: str = Field(
        pattern=r"^[A-Za-z0-9_-]+$",
        max_length=64,
        description="Letters, digits, - and _. Also the file name.",
    )
    description: str = Field(default="", description="Shown by `popmap styles list`.")
    background: Color = Field(default="#F1F1EE", description="Fills the whole image.")
    stops: tuple[Color, ...] = Field(
        default=MINT_STOPS,
        min_length=2,
        max_length=9,
        description="2 to 9 colors, low density to high.",
    )
    scale: Literal["log", "quantile", "linear"] = Field(
        default="log", description="How density maps to 0..1."
    )
    clip_percentiles: tuple[float, float] = Field(
        default=(1.0, 99.8), description="Low then high, each 0 to 100. Used by log and linear."
    )
    gamma: float = Field(default=1.0, gt=0, description="t = t ** gamma. Greater than 0.")
    glow: Glow = Field(default=Glow(), description="Optional glow for dark styles.")
    title: Title = Field(default=Title(), description="Title block.")
    credit: Credit = Field(default=Credit(), description="Credit line.")

    @field_validator("clip_percentiles")
    @classmethod
    def _clip_order(cls, v: tuple[float, float]) -> tuple[float, float]:
        lo, hi = v
        if not 0 <= lo < hi <= 100:
            raise ValueError("must satisfy 0 <= low < high <= 100")
        return v

    def to_json(self) -> str:
        return self.model_dump_json(indent=2) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Style:
        return cls.model_validate_json(text)

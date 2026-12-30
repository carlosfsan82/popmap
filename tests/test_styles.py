"""Styles round-trip through JSON and bad styles are rejected."""

from importlib.resources import files

import pytest
from pydantic import ValidationError

from popmap.styles.model import Style
from popmap.styles.store import BUILT_IN, load_builtin


def test_presets_load() -> None:
    presets = files("popmap.styles") / "presets"
    assert sorted(p.name.removesuffix(".json") for p in presets.iterdir()) == sorted(BUILT_IN)
    for name in BUILT_IN:
        style = load_builtin(name)
        assert style.name == name
        text = (presets / f"{name}.json").read_text("utf-8")
        assert text == style.to_json()  # saved with Style.to_json, canonical field order


def test_round_trip() -> None:
    style = Style.model_validate(
        {
            "name": "neon",
            "background": "#000",
            "stops": ["#112233", "#abcdef", "#FFF"],
            "scale": "quantile",
            "clip_percentiles": [2, 98],
            "gamma": 0.8,
            "glow": {"strength": 0.3},
            "title": {"position": "bottom", "lead_in": ""},
            "credit": {"show": False},
        }
    )
    text = style.to_json()
    assert Style.from_json(text) == style
    assert list(Style.from_json(text).model_dump()) == list(Style.model_fields)  # table order


def test_rejects_bad_color() -> None:
    with pytest.raises(ValidationError, match="stops.1"):
        Style.model_validate({"name": "x", "stops": ["#000", "#GG0000"]})


def test_rejects_unknown_field() -> None:
    with pytest.raises(ValidationError, match="glow.strenght"):
        Style.from_json('{"name": "x", "glow": {"strenght": 0.3}}')


def test_rejects_too_few_stops() -> None:
    with pytest.raises(ValidationError, match="stops"):
        Style.model_validate({"name": "x", "stops": ["#000"]})

"""Find, list, save, and delete styles (built-in presets, user styles, and style files given by
path), and apply overrides.
"""

import json
import os
import re
from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import ValidationError

from popmap.errors import (
    BuiltInStyleError,
    StyleExistsError,
    StyleFileError,
    StyleNotFoundError,
    StyleValidationError,
)
from popmap.settings import STYLES_DIR
from popmap.styles.model import HEX, Style

BUILT_IN = ("dusk", "ember", "ink", "mint", "ocean")
DEFAULT_STYLE = "mint"


def load_builtin(name: str) -> Style:
    """The built-in style `name`, read from the package's `presets/` folder."""
    return Style.from_json((files("popmap.styles") / "presets" / f"{name}.json").read_text("utf-8"))


def resolve(ref: str) -> Style:
    """The style `ref` names: a file path, else a user style, else a built-in."""
    if ref.endswith(".json") or "/" in ref or os.sep in ref:
        return _load_file(Path(ref), label=ref)
    user = STYLES_DIR / f"{ref}.json"
    if user.is_file():
        return _load_file(user, label=ref)
    if ref in BUILT_IN:
        return load_builtin(ref)
    raise _not_found(ref)


Origin = Literal["builtin", "user", "user (overrides builtin)"]


class StyleEntry(NamedTuple):
    name: str
    description: str
    origin: Origin


def list_styles() -> list[StyleEntry]:
    """Every style by name: user styles (which hide a built-in of the same name) and built-ins."""
    entries = []
    for name in _names():
        origin: Origin = "builtin"
        if (STYLES_DIR / f"{name}.json").is_file():
            origin = "user (overrides builtin)" if name in BUILT_IN else "user"
        entries.append(StyleEntry(name, resolve(name).description, origin))
    return entries


def check_save_name(name: str) -> None:
    """Fail unless `name` is a valid style name with no user style saved under it yet."""
    if not _valid_name(name):
        raise StyleValidationError(
            f"--save-style: '{name}' is not a valid style name.",
            "Use only letters, digits, - and _.",
        )
    if (STYLES_DIR / f"{name}.json").is_file():
        raise StyleExistsError(
            f"A user style named '{name}' already exists.",
            f"Run `popmap styles delete {name}` or pick another name.",
        )


def save(style: Style, name: str) -> Path:
    """Save `style` as the user style `name`, which hides a built-in of the same name."""
    check_save_name(name)
    STYLES_DIR.mkdir(parents=True, exist_ok=True)
    path = STYLES_DIR / f"{name}.json"
    tmp = path.with_name(path.name + ".part")
    try:
        tmp.write_text(style.model_copy(update={"name": name}).to_json(), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def delete(name: str) -> None:
    """Delete the user style `name`. A built-in of the same name shows again."""
    # The name check keeps `../x` from reaching files outside the styles folder.
    path = STYLES_DIR / f"{name}.json"
    if _valid_name(name) and path.is_file():
        path.unlink()
    elif name in BUILT_IN:
        raise BuiltInStyleError(f"'{name}' is a built-in style and cannot be deleted.")
    else:
        raise _not_found(name)


def _not_found(name: str) -> StyleNotFoundError:
    return StyleNotFoundError(f"No style named '{name}'.", f"Available: {', '.join(_names())}.")


# Style field → the render option that overrides it, so errors name what the user typed.
OVERRIDE_OPTIONS = {
    "background": "--background",
    "stops": "--stops",
    "scale": "--scale",
    "clip_percentiles": "--clip",
    "gamma": "--gamma",
    "glow.strength": "--glow",
    "title.color": "--title-color",
    "title.lead_in_color": "--lead-in-color",
    "credit.color": "--credit-color",
    "title.show": "--no-title",
    "title.lead_in": "--lead-in",
    "title.position": "--title-position",
    "credit.show": "--no-credit",
}


def apply_overrides(base: Style, overrides: Mapping[str, object]) -> Style:
    """`base` with dotted keys such as `glow.strength` replaced, validated once."""
    if not overrides:
        return base
    data = base.model_dump()
    for key, value in overrides.items():
        *parents, leaf = key.split(".")
        node = data
        for part in parents:
            node = node[part]
        node[leaf] = value
    try:
        return Style.model_validate(data)
    except ValidationError as e:
        path, msg = _validation_parts(e)
        key = next((k for k in overrides if path == k or path.startswith(k + ".")), path)
        raise StyleValidationError(f"{OVERRIDE_OPTIONS.get(key, key)}: {msg}") from None


def _valid_name(name: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) is not None


def _names() -> list[str]:
    user = {p.stem for p in STYLES_DIR.glob("*.json")} if STYLES_DIR.is_dir() else set()
    return sorted(user | set(BUILT_IN))


def _load_file(path: Path, *, label: str) -> Style:
    try:
        data = json.loads(path.read_text("utf-8"))
    except OSError as e:
        raise StyleFileError(f"Cannot read style file {path}: {e.strerror or e}.") from None
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        where = f" (line {e.lineno})" if isinstance(e, json.JSONDecodeError) else ""
        raise StyleFileError(f"Cannot read style file {path}: not valid JSON{where}.") from None
    try:
        return Style.model_validate(data)
    except ValidationError as e:
        raise StyleValidationError(f"Style '{label}': {_validation_message(e)}") from None


def _validation_message(e: ValidationError) -> str:
    """The first problem as one line: `field.path: message`."""
    path, msg = _validation_parts(e)
    return f"{path}: {msg}"


def _validation_parts(e: ValidationError) -> tuple[str, str]:
    """The first problem's dotted field path and message."""
    err = e.errors()[0]
    path = ".".join(str(part) for part in err["loc"]) or "style"
    if err["type"] == "string_pattern_mismatch" and err["ctx"]["pattern"] == HEX:
        msg = f"{err['input']!r} is not a #RGB or #RRGGBB color."
    else:
        msg = err["msg"].removeprefix("Value error, ") + "."
    return path, msg

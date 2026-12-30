"""Command-line interface. Parses options, calls the pipeline or the style store, and prints."""

import logging
from pathlib import Path
from typing import Annotated, Any, Literal

import typer

from popmap import pipeline
from popmap.cache import default_cache
from popmap.errors import PopmapError
from popmap.pipeline import CanvasRequest, RenderRequest
from popmap.regions.bbox import parse as parse_bbox
from popmap.regions.model import RegionRequest
from popmap.styles import store
from popmap.styles.store import DEFAULT_STYLE


class _App(typer.Typer):
    """Typer app that prints a PopmapError as one stderr line and exits with code 1."""

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        # Progress and warnings go to stderr; stdout stays for the output path.
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        try:
            return super().__call__(*args, **kwargs)
        except PopmapError as e:
            typer.echo(f"Error: {e}", err=True)
            raise SystemExit(1) from None


app = _App(
    help="Minimalist population density posters.\n\n"
    "Examples:\n\n"
    "  popmap render --country BRA\n\n"
    "  popmap cache info",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)
styles_app = typer.Typer(
    help="List, show, and delete styles.\n\nExamples:\n\n  popmap styles list\n\n"
    "  popmap styles show ember",
    no_args_is_help=True,
)
cache_app = typer.Typer(
    help="Inspect and clear the download cache.\n\nExamples:\n\n  popmap cache info",
    no_args_is_help=True,
)
app.add_typer(styles_app, name="styles")
app.add_typer(cache_app, name="cache")


@app.command()
def render(
    country: str | None = typer.Option(None, help="Country as ISO2, ISO3, or English name."),
    admin1: str | None = typer.Option(None, help="State or province; needs --country."),
    admin2: str | None = typer.Option(None, help="County or district; needs --country."),
    place: str | None = typer.Option(None, help="Named place such as a city."),
    place_result: int = typer.Option(
        1, min=1, help="Which --place candidate with an outline to use (1 = first)."
    ),
    geojson: Annotated[
        Path | None, typer.Option(help="GeoJSON file with the region's outline.")
    ] = None,
    bbox: str | None = typer.Option(
        None, metavar="W,S,E,N", help="Bounding box in degrees; W > E crosses the antimeridian."
    ),
    all_parts: bool = typer.Option(
        False, "--all-parts", help="Keep far-flung parts such as remote islands."
    ),
    crs: str | None = typer.Option(None, help="Projection override, any CRS pyproj accepts."),
    orientation: Literal["auto", "portrait", "landscape"] = typer.Option(
        "auto", help="Canvas orientation; auto picks from the region's projected shape."
    ),
    width: int | None = typer.Option(None, min=1, help="Exact canvas width; needs --height."),
    height: int | None = typer.Option(None, min=1, help="Exact canvas height; needs --width."),
    preview: bool = typer.Option(False, "--preview", help="Quick render at 1/4 size."),
    style: str = typer.Option(
        DEFAULT_STYLE, help="Style name (see `popmap styles list`) or path to a .json file."
    ),
    background: str | None = typer.Option(None, help="Background color, #RGB or #RRGGBB."),
    stops: str | None = typer.Option(
        None, metavar="C1,C2,...", help="2 to 9 comma-separated colors, low density to high."
    ),
    scale: str | None = typer.Option(None, help="Density scale: log, quantile, or linear."),
    clip: str | None = typer.Option(
        None, metavar="LOW,HIGH", help="Clip percentiles for log and linear, e.g. 1,99.8."
    ),
    gamma: float | None = typer.Option(None, help="t = t ** gamma; below 1 brightens."),
    glow: float | None = typer.Option(None, help="Glow strength, 0 to 1; 0 turns it off."),
    title_color: str | None = typer.Option(None, help="Color of the region name."),
    lead_in_color: str | None = typer.Option(None, help="Color of the lead-in line."),
    credit_color: str | None = typer.Option(None, help="Color of the credit line."),
    title: str | None = typer.Option(
        None, help="Name line text, drawn in capitals. Default: the region's name."
    ),
    no_title: bool = typer.Option(False, "--no-title", help="No title; the map uses its space."),
    lead_in: str | None = typer.Option(
        None, help='Line above the name. Default: "Population Density of"; "" hides it.'
    ),
    title_position: str | None = typer.Option(None, help="Title band: top or bottom."),
    no_credit: bool = typer.Option(
        False, "--no-credit", help="No credit line on the image; the sidecar keeps it."
    ),
    font: Annotated[
        Path | None, typer.Option(help="Font file (.ttf, .otf, .ttc) for the title and credit.")
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option("--out", "-o", help="Output PNG. Default: ./<region>-<style>[-preview].png."),
    ] = None,
    save_style: str | None = typer.Option(
        None, metavar="NAME", help="After rendering, save the style with overrides as NAME."
    ),
) -> None:
    """Render a population density poster to PNG.

    Examples:

      popmap render --country BRA

      popmap render --country BRA --preview

      popmap render --country BRA --style ember

      popmap render --country BRA --style ./my-style.json

      popmap render --country BRA --style ember --stops "#1B1B3A,#A74482,#FF3562" --glow 0.4

      popmap render --country BRA --style ember --background "#000000" --save-style neon

      popmap render --country "United States"

      popmap render --country COD --title "Democratic Republic of the Congo"

      popmap render --country BRA --title-position bottom --lead-in ""

      popmap render --country BRA --no-title --no-credit

      popmap render --country NOR --orientation landscape -o norway.png

      popmap render --place "Lisbon, Portugal" --preview

      popmap render --bbox -74.3,40.4,-73.6,41.0 --title "New York"
    """
    overrides = {  # style field → value; None means "not given"
        "background": background,
        "stops": _split(stops),
        "scale": scale,
        "clip_percentiles": _split(clip),
        "gamma": gamma,
        "glow.strength": glow,
        "title.color": title_color,
        "title.lead_in_color": lead_in_color,
        "credit.color": credit_color,
        "title.show": False if no_title else None,
        "title.lead_in": lead_in,
        "title.position": title_position,
        "credit.show": False if no_credit else None,
    }
    result = pipeline.render(
        RenderRequest(
            region=RegionRequest(
                country=country,
                admin1=admin1,
                admin2=admin2,
                place=place,
                place_result=place_result,
                geojson=geojson,
                bbox=None if bbox is None else parse_bbox(bbox),
                all_parts=all_parts,
            ),
            canvas=CanvasRequest(orientation, width, height, preview),
            style_ref=style,
            overrides={k: v for k, v in overrides.items() if v is not None},
            crs=crs,
            title=title,
            font=font,
            out=out,
            save_style=save_style,
        )
    )
    typer.echo(f"Total population drawn: {result.total_population:,.0f}", err=True)
    typer.echo(str(result.png_path))


def _split(value: str | None) -> list[str] | None:
    """A comma-separated option as a list; the Style model validates the items."""
    return None if value is None else [part.strip() for part in value.split(",")]


@styles_app.command("list")
def styles_list() -> None:
    """List every style with its description and where it comes from.

    Examples:

      popmap styles list
    """
    entries = store.list_styles()
    name_w = max(len(e.name) for e in entries)
    origin_w = max(len(e.origin) for e in entries)
    for e in entries:
        typer.echo(f"{e.name:<{name_w}}  {e.origin:<{origin_w}}  {e.description}".rstrip())


@styles_app.command("show")
def styles_show(name: str = typer.Argument(help="Style name or path to a .json file.")) -> None:
    """Print a style's JSON, as it would be saved.

    Examples:

      popmap styles show mint

      popmap styles show ember > my-style.json
    """
    typer.echo(store.resolve(name).to_json(), nl=False)


@styles_app.command("delete")
def styles_delete(name: str = typer.Argument(help="Name of a user style.")) -> None:
    """Delete a user style. Built-in styles cannot be deleted.

    If the user style has the same name as a built-in, the built-in is used again.

    Examples:

      popmap styles delete my-style
    """
    store.delete(name)
    typer.echo(f"Deleted style '{name}'.", err=True)


# Cache kind folder (see cache.py) → label shown by `cache info`.
_CACHE_KINDS = {
    "kontur": "population files",
    "boundaries": "boundaries",
    "places": "place lookups",
    "grids": "density grids",
    "api": "API metadata",
}


def _size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    for unit, scale in (("KB", 1024), ("MB", 1024**2), ("GB", 1024**3)):
        if n < scale * 1024 or unit == "GB":
            return f"{n / scale:.1f} {unit}"
    raise AssertionError  # unreachable: the GB branch always returns


@cache_app.command("info")
def cache_info() -> None:
    """Show the cache folder and how much space each kind of entry uses."""
    cache = default_cache()
    sizes = cache.info()
    typer.echo(f"Cache: {cache.root}")
    typer.echo(f"Total: {_size(sum(sizes.values()))}")
    for kind in [*_CACHE_KINDS, *sorted(sizes.keys() - _CACHE_KINDS.keys())]:
        typer.echo(f"  {_CACHE_KINDS.get(kind, kind):<17} {_size(sizes.get(kind, 0)):>10}")


@cache_app.command("clear")
def cache_clear() -> None:
    """Delete everything in the cache, without asking. Saved styles are kept."""
    typer.echo(f"Freed {_size(default_cache().clear())}")

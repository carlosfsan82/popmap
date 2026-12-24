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
styles_app = typer.Typer(help="List, show, and delete styles.", no_args_is_help=True)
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
    title: str | None = typer.Option(
        None, help="Name line text, drawn in capitals. Default: the region's name."
    ),
    out: Annotated[
        Path | None,
        typer.Option("--out", "-o", help="Output PNG. Default: ./<region>-<style>[-preview].png."),
    ] = None,
) -> None:
    """Render a population density poster to PNG.

    Examples:

      popmap render --country BRA

      popmap render --country BRA --preview

      popmap render --country "United States"

      popmap render --country COD --title "Democratic Republic of the Congo"

      popmap render --country NOR --orientation landscape -o norway.png

      popmap render --place "Lisbon, Portugal" --preview

      popmap render --bbox -74.3,40.4,-73.6,41.0 --title "New York"
    """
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
            crs=crs,
            title=title,
            out=out,
        )
    )
    typer.echo(f"Total population drawn: {result.total_population:,.0f}", err=True)
    typer.echo(str(result.png_path))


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
